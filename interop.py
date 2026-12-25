"""Measure selected object dictionary fields using four real importers."""
import configparser
import hashlib
import json
import locale
import platform
import subprocess
import sys
import warnings
from importlib.metadata import version
from pathlib import Path

import canopen
import dcf

from structures import structured_cases

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results"
PROBE = ROOT / "bin/Debug/net10.0/Probe.dll"
NODE = 17
TOOLS = {"python": version("canopen"), "lely": version("dcf-tools"),
         "cankit": "1.8.0", "editor": "4.2.3"}


def fields(name, dtype, pdo, initial, parameter, kind=7):
    return dict(kind=kind, name=name, type=dtype, pdo=pdo, initial=initial, parameter=parameter)


def cases():
    base = (ROOT / "base.eds").read_text(encoding="ascii")
    header, entry = base.split("[2000]\n")
    for filename, change, expected, encoding in [
        ("base.eds", {}, {}, "ascii"),
        ("hex.eds", {"DefaultValue": "0x002A"}, {}, "ascii"),
        ("signed.eds", {"DataType": "0x0003", "DefaultValue": "-7"},
         {"type": 3, "initial": -7}, "ascii"),
        ("u24.eds", {"DataType": "0x0016", "DefaultValue": "16777215"},
         {"type": 22, "initial": 16777215}, "ascii"),
        ("node.eds", {"DefaultValue": "$NODEID+0x180"}, {"initial": 401}, "ascii"),
        ("pdo.eds", {"PDOMapping": "1"}, {"pdo": True}, "ascii"),
        ("utf8.eds", {"ParameterName": "Öldruck"}, {"name": "Öldruck"}, "utf-8"),
        ("bom.eds", {}, {}, "utf-8-sig"),
        ("latin1.eds", {"ParameterName": "Öldruck"}, {"name": "Öldruck"}, "latin-1"),
        ("zero.dcf", {"ParameterValue": "0"}, {"parameter": 0}, "ascii"),
        ("override.dcf", {"ParameterValue": "99"}, {"parameter": 99}, "ascii"),
    ]:
        prefix = header.replace("FileName=base.eds", "FileName=" + filename)
        if filename.endswith(".dcf"):
            prefix += f"[DeviceComissioning]\nNodeID={NODE}\nBaudrate=250\n\n"
        values = dict(line.split("=", 1) for line in entry.strip().splitlines())
        values.update(change)
        text = prefix + "[2000]\n" + "".join(f"{k}={v}\n" for k, v in values.items())
        data = text.replace("\n", "\r\n").encode(encoding)
        yield filename, data, {"2000:00": fields("Pressure", 6, False, 42, None) | expected}

    for filename, text, expected in structured_cases(base, NODE):
        text = text.replace("FileName=base.eds", "FileName=" + filename)
        yield filename, text.replace("\n", "\r\n").encode("ascii"), expected


class ImportFailure(Exception):
    pass


def read(tool, path, addresses):
    if tool == "python":
        device = canopen.import_od(str(path), node_id=NODE)
    elif tool == "lely":
        cfg = dcf.parse_file(str(path))
        if not dcf.lint(cfg):
            raise ImportFailure("dcf.lint returned false")
        device = dcf.Device(cfg, {"NODEID": NODE})
    else:
        return read_dotnet(tool, path, addresses)

    rows = {}
    for key in addresses:
        index, sub = (int(part, 16) for part in key.split(":"))
        try:
            parent = device[index]
            if tool == "python":
                scalar = isinstance(parent, canopen.objectdictionary.ODVariable)
                if scalar and sub != 0:
                    continue
                obj = parent if scalar else parent[sub]
                kind = 7 if scalar else 8 if isinstance(parent, canopen.objectdictionary.ODArray) else 9
                rows[key] = fields(obj.name, obj.data_type, obj.pdo_mappable,
                                   obj.default, obj.value, kind)
            else:
                obj = parent[sub]
                actual = obj.parse_value() if hasattr(obj, "parameter_value") else None
                rows[key] = fields(obj.name, obj.data_type.index, obj.pdo_mapping,
                                   obj.default_value.parse(obj.env), actual, parent.object_type)
        except KeyError:
            # Missing OD entries are differences, even if the file imported successfully.
            continue
    return rows


def read_dotnet(tool, path, addresses):
    proc = subprocess.run(["dotnet", str(PROBE), tool, str(path), *addresses],
                          capture_output=True, text=True, timeout=30)
    if proc.returncode == 1:
        raise ImportFailure(proc.stderr.strip())
    proc.check_returncode()
    if proc.stderr:
        warnings.warn(proc.stderr.strip())
    return json.loads(proc.stdout)


def number(value):
    if value in ("", None):
        return None
    if isinstance(value, int):
        return value
    if value.upper().startswith("$NODEID+"):
        return NODE + int(value[8:], 0)
    return int(value, 0)


def differences(expected, observed):
    changes = []
    for address, fields in expected.items():
        if address not in observed:
            changes.append(f"{address}.missing")
            continue
        for key, value in fields.items():
            if key not in observed[address] or observed[address][key] != value:
                changes.append(f"{address}.{key}")
    return changes


def pdo_layout(rows, comm):
    """Derive a layout from imported values without opening a bus."""
    def value(index, sub):
        fields = rows[f"{index:04X}:{sub:02X}"]
        return fields["initial"] if fields["parameter"] is None else fields["parameter"]

    cob = value(comm, 1)
    extended = bool(cob & (1 << 29))
    mapping = comm + 0x200
    bits = 0
    slots = []
    for sub in range(1, value(mapping, 0) + 1):
        word = value(mapping, sub)
        target = f"{word >> 16:04X}:{(word >> 8) & 255:02X}"
        slots.append(dict(target=target, offset=bits, bits=word & 255))
        bits += word & 255
    return dict(direction="TX" if comm == 0x1800 else "RX",
                can_id=cob & (0x1FFFFFFF if extended else 0x7FF),
                enabled=not bool(cob & (1 << 31)), extended=extended,
                transmission_type=value(comm, 2), bits=bits, slots=slots)


def observe(tool, path, expected):
    row = {}
    with warnings.catch_warnings(record=True) as messages:
        warnings.simplefilter("always")
        try:
            raw = row["raw"] = read(tool, path, expected.keys())
            observed = row["observed"] = {
                address: obj | {key: number(obj[key]) for key in ("initial", "parameter")}
                for address, obj in raw.items()
            }
            changes = row["differences"] = differences(expected, observed)
            row["status"] = "different" if changes else "match"
            for comm in (0x1400, 0x1800):
                if f"{comm:X}:01" in expected and not changes:
                    row["derived_pdo"] = pdo_layout(observed, comm)
        except (ImportFailure, configparser.Error, UnicodeError) as error:
            row.update(status="import-error", detail=str(error).replace(str(path), path.name))
        except Exception as error:
            row.update(status="error", detail=repr(error))
        row["warnings"] = [str(message.message) for message in messages]
    return row


def profiles(report):
    """Keep target-specific evidence tied to exact fixtures and importer versions."""
    targets = {}
    for tool, release in report["tools"].items():
        observations = {}
        for name, fixture in report["fixtures"].items():
            row = fixture["observations"][tool]
            observations[name] = dict(status=row["status"], differences=row.get("differences", []))
        targets[tool] = dict(version=release, observations=observations)
    return dict(schema=1, suite="canopen-interop", node=report["node"],
                platform=report["platform"], encoding=report["encoding"],
                python=report["python"], evidence_schema=report["schema"],
                fixtures={name: case["sha256"] for name, case in report["fixtures"].items()},
                targets=targets)


def main():
    directory = OUT / "fixtures"
    directory.mkdir(parents=True, exist_ok=True)
    records = {}
    lines = ["| Fixture | " + " | ".join(TOOLS) + " |", "|---|" + "---|" * len(TOOLS)]
    failed = False
    for name, data, expected in cases():
        path = directory / name
        path.write_bytes(data)
        rows = {tool: observe(tool, path, expected) for tool in TOOLS}
        records[name] = dict(sha256=hashlib.sha256(data).hexdigest(),
                             expected=expected, observations=rows)
        statuses = [row["status"] for row in rows.values()]
        lines.append("| " + name + " | " + " | ".join(statuses) + " |")
        failed |= "error" in statuses or (name == "base.eds" and set(statuses) != {"match"})
    report = dict(schema=2, tools=TOOLS, python=platform.python_version(), node=NODE,
                  encoding=locale.getpreferredencoding(False), platform=platform.system(),
                  fixtures=records)
    (OUT / "evidence.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (OUT / "profiles.json").write_text(json.dumps(profiles(report), indent=2) + "\n", encoding="utf-8")
    summary = "\n".join(lines) + "\n"
    (OUT / "matrix.md").write_text(summary, encoding="utf-8")
    print(summary)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
