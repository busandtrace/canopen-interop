"""Generate offline research plans, validate observations and launch CODESYS on Windows."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import uuid

from jsonschema import Draft202012Validator, FormatChecker

import interop
from codesys_probe import CONVERTER

ROOT = interop.ROOT
OUT = interop.OUT / "vendors"


def load(path):
    return strict_json(path.read_text(encoding="utf-8-sig"))


def strict_json(text):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError("Duplicate JSON key")
        return obj
    def invalid_number(token):
        raise ValueError("Non-JSON number " + token)
    return json.loads(text, object_pairs_hook=unique, parse_constant=invalid_number)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def validate(schema, obj):
    model = load(ROOT / ("vendor-" + schema + ".schema.json"))
    Draft202012Validator.check_schema(model)
    Draft202012Validator(model, format_checker=FormatChecker()).validate(obj)


def catalog(data=None):
    data = load(ROOT / "vendor-profiles.json") if data is None else data
    validate("profiles", data)
    seen = set()
    for target in data["targets"].values():
        for rule in target["rules"]:
            key = rule["id"]
            if key in seen:
                raise ValueError("Duplicate rule " + key)
            seen.add(key)
            for ref in rule["sources"]:
                if ref not in data["sources"]:
                    raise ValueError("Unknown source " + ref)
                if data["sources"][ref]["kind"] in ("community", "application-note") and rule["status"] != "reported":
                    raise ValueError("Third-party evidence must be reported")
    return data


def check_evidence(row, plan):
    validate("evidence", row)
    # The optional RFC 3339 dependency of jsonschema is not guaranteed to be installed.
    datetime.fromisoformat(row["utc"])
    target = plan["catalog"]["targets"].get(row["target"])
    if not target:
        raise ValueError("Unknown target")
    if target["version"] and target["version"] != row["version"]:
        raise ValueError("Target version mismatch")
    case = plan["cases"].get(row["fixture"])
    variant = case and case["targets"][row["target"]].get("variant")
    if not case or row["sha256"] not in (case["sha256"], variant and variant["sha256"]):
        raise ValueError("Fixture not in the reviewed suite or SHA-256 mismatch")
    if row["target"] == "codesys" and row["method"] == "automated":
        details = row["details"]
        if (row["scope"] != "import" or details.get("converter") != CONVERTER
                or any(row[k] != details.get(k) for k in ("fixture", "sha256", "version", "outcome"))):
            raise ValueError("Inconsistent CODESYS evidence")
        if row["outcome"] == "imported" and not (details.get("exit_code") == 0 and
                details.get("cleanup_ok") is True and details.get("readback") is True
                and details.get("device_id")):
            raise ValueError("Missing CODESYS readback or cleanup")
    if row["outcome"] in ("match", "different"):
        details = row["details"]
        equal = json.dumps(details["expected"], sort_keys=True) == json.dumps(details["observed"], sort_keys=True)
        if (not isinstance(details["expected"], dict) or not details["expected"]
                or not isinstance(details["observed"], dict) or equal != (row["outcome"] == "match")):
            raise ValueError("Inconsistent comparison")


def mapped_arrays(expected):
    """Follow active PDO slots in the suite's expected OD, including DCF overrides."""
    def value(key):
        entry = expected.get(key, {})
        return entry["parameter"] if entry.get("parameter") is not None else entry.get("initial")

    arrays = set()
    for key in expected:
        index, sub = key.split(":")
        if sub != "00" or (int(index, 16) & 0xFE00) not in (0x1600, 0x1A00):
            continue
        for seq in range(1, (value(key) or 0) + 1):
            word = value(f"{index}:{seq:02X}")
            if word:
                addr = f"{word >> 16:04X}:{(word >> 8) & 255:02X}"
                if expected.get(addr, {}).get("kind") == 8:
                    arrays.add(addr[:4])
    return sorted(arrays)


def prepare(directory=OUT):
    data = catalog()
    hashes = load(ROOT / "profiles.json")["fixtures"]
    cases = {}
    for name, content, expected in interop.cases():
        digest = sha256(content).hexdigest()
        if digest != hashes.get(name) or name in cases:
            raise ValueError("Unexpected fixture " + name)
        arrays = mapped_arrays(expected)
        by_target = {}
        for slug, target in data["targets"].items():
            rules = [r for r in target["rules"] if name.split(".")[-1] in r["formats"]
                     and (r["when"] == "all" or arrays)]
            by_target[slug] = {"rules": [r["id"] for r in rules], "outcome": "untested"}
            for rule in rules:
                if "marker" in rule:
                    variant = content
                    for index in arrays:
                        header = ("[" + index + "]\r\n").encode("ascii")
                        if variant.count(header) != 1:
                            raise ValueError("Ambiguous array " + index)
                        variant = variant.replace(header, rule["marker"].encode("ascii") + b"\r\n" + header)
                    destination = directory / slug / name
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(variant)
                    by_target[slug]["variant"] = dict(path=f"{slug}/{name}",
                                                       sha256=sha256(variant).hexdigest())
        path = directory / "inputs" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        cases[name] = dict(sha256=digest, mapped_arrays=arrays, targets=by_target)
    if cases.keys() != hashes.keys():
        raise ValueError("Missing fixtures")
    plan = {"schema": 1, "catalog": data, "cases": cases}
    save(directory / "plan.json", plan)
    return plan


def run_one(exe, profile, name, plan, run_dir, launch=subprocess.run):
    digest = plan["cases"][name]["sha256"]
    work = run_dir / Path(name).name
    work.mkdir(parents=True)
    source = "canopen-interop-" + uuid.uuid4().hex
    payload = (OUT / "inputs" / name).read_bytes()
    if sha256(payload).hexdigest() != digest:
        raise ValueError("Fixture changed before launch")
    (work / name).write_bytes(payload)
    request = work / "request.json"
    save(request, dict(fixture=name, source=source, sha256=digest))
    cmd = [str(exe), "--profile=" + profile, "--noUI", "--runscript=" + str(ROOT / "codesys_probe.py")]
    try:
        proc = launch(cmd, cwd=work, env=dict(os.environ, CANOPEN_INTEROP_REQUEST=str(request)),
                      timeout=180, capture_output=True)
    except (OSError, subprocess.TimeoutExpired) as exc:
        save(work / "failure.json", dict(source=source, stage="launch", reason=str(exc)))
        raise RuntimeError(f"Launch failed. Check source {source} and {work}") from exc
    (work / "stdout.log").write_bytes(proc.stdout)
    (work / "stderr.log").write_bytes(proc.stderr)
    if not (work / "response.json").is_file():
        save(work / "failure.json", dict(source=source, stage="response", exit_code=proc.returncode))
        raise RuntimeError(f"No response. Check source {source} and {work}")
    reply = load(work / "response.json")
    if reply["source"] != source or reply["sha256"] != digest or reply["fixture"] != name:
        raise ValueError("Unrelated response")
    if reply["outcome"] not in ("imported", "inconclusive", "error"):
        raise ValueError("Unexpected CODESYS outcome")
    if proc.returncode or reply["cleanup_ok"] is not True:
        reply["outcome"] = "error"
    reply["exit_code"] = proc.returncode
    row = dict(schema=1, target="codesys", version=reply["version"], profile=profile,
               fixture=name, sha256=digest, method="automated", scope="import",
               utc=datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
               outcome=reply["outcome"], details=reply)
    check_evidence(row, plan)
    save(work / "evidence.json", row)
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    cmd = parser.add_subparsers(dest="action", required=True)
    cmd.add_parser("plan")
    verify = cmd.add_parser("validate")
    verify.add_argument("files", nargs="+", type=Path)
    codesys = cmd.add_parser("codesys")
    codesys.add_argument("--exe", type=Path)
    codesys.add_argument("--profile")
    codesys.add_argument("--fixture", action="append")
    codesys.add_argument("--include-dcf", action="store_true")
    codesys.add_argument("--execute", action="store_true")
    args = parser.parse_args()
    plan = prepare()
    if args.action == "validate":
        for path in args.files:
            check_evidence(load(path), plan)
            print("Validated", path)
        return 0
    cases = plan["cases"]
    if args.action == "plan":
        print(OUT / "plan.json")
        return 0
    selected = args.fixture or [n for n in cases if n.endswith(".eds") or args.include_dcf]
    if len(set(selected)) != len(selected) or any(n not in cases for n in selected):
        parser.error("Choose unique fixture names from the reviewed suite")
    if not args.include_dcf and any(n.endswith(".dcf") for n in selected):
        parser.error("Experimental DCF conversion requires --include-dcf")
    if not args.execute:
        print("Dry run. No IDE started.", *selected, sep="\n")
        return 0
    if os.name != "nt" or not args.profile or not args.exe or not args.exe.is_file():
        parser.error("Execution requires Windows, --exe and --profile")
    run_dir = OUT / "runs" / uuid.uuid4().hex
    print(run_dir, flush=True)
    failed = False
    for name in selected:
        row = run_one(args.exe.resolve(), args.profile, name, plan, run_dir)
        print(name, row["outcome"], flush=True)
        failed |= row["outcome"] != "imported"
        if row["outcome"] == "error":
            break
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
