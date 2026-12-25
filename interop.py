"""Measure selected OD fields at 0x2000:00 using four real importers."""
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

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "results"
PROBE = ROOT / "bin/Debug/net10.0/Probe.dll"
NODE = 17
TOOLS = {"python": version("canopen"), "lely": version("dcf-tools"),
         "cankit": "1.8.0", "editor": "4.2.3"}


def fields(name, dtype, pdo, initial, parameter):
    return dict(name=name, type=dtype, pdo=pdo, initial=initial, parameter=parameter)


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
        yield filename, data, fields("Pressure", 6, False, 42, None) | expected


class ImportFailure(Exception):
    pass


def read(tool, path):
    if tool == "python":
        obj = canopen.import_od(str(path), node_id=NODE)[0x2000]
        return fields(obj.name, obj.data_type, obj.pdo_mappable, obj.default, obj.value)
    if tool == "lely":
        cfg = dcf.parse_file(str(path))
        if not dcf.lint(cfg):
            raise ImportFailure("dcf.lint returned false")
        obj = dcf.Device(cfg, {"NODEID": NODE})[0x2000][0]
        actual = obj.parse_value() if hasattr(obj, "parameter_value") else None
        return fields(obj.name, obj.data_type.index, obj.pdo_mapping,
                      obj.default_value.parse(obj.env), actual)
    proc = subprocess.run(["dotnet", str(PROBE), tool, str(path)],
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


def observe(tool, path, expected):
    row = {}
    with warnings.catch_warnings(record=True) as messages:
        warnings.simplefilter("always")
        try:
            raw = row["raw"] = read(tool, path)
            observed = row["observed"] = raw | {
                key: number(raw[key]) for key in ("initial", "parameter")
            }
            row["status"] = "match" if observed == expected else "different"
        except (ImportFailure, configparser.Error, UnicodeError, KeyError) as error:
            row.update(status="import-error", detail=str(error).replace(str(path), path.name))
        except Exception as error:
            row.update(status="error", detail=repr(error))
        row["warnings"] = [str(message.message) for message in messages]
    return row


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
    report = dict(schema=1, tools=TOOLS, python=platform.python_version(), node=NODE,
                  encoding=locale.getpreferredencoding(False), platform=platform.system(),
                  address="0x2000:00", fixtures=records)
    (OUT / "evidence.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    summary = "\n".join(lines) + "\n"
    (OUT / "matrix.md").write_text(summary, encoding="utf-8")
    print(summary)
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
