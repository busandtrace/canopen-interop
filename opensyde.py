"""Build the pinned probe once per run and preserve the native Core result."""
from functools import cache
from hashlib import sha256
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent
REVISION = "7bf726228cb07ddbae67ae53a5361f8bfc26412d"
CORE = ROOT / "vendor/openSYDE/opensyde_tool/libs/opensyde_core"
INCLUDES = ("precompiled_headers", "imports", "scl", "stwerrors", "stwtypes", "util",
            "logging", "kefex_diaglib/tgl_linux", "kefex_diaglib/dl_string_resources")
SOURCES = ("imports/C_OscCanOpen*.cpp", "scl/*.cpp", "kefex_diaglib/tgl_linux/TglFile.cpp")
DIGEST = "dc5021edf8aa258745ba195fbfd1170510ab29a13f9aff659eaeb10aa90c9404"


def fingerprint(core):
    files = sorted({path for pattern in SOURCES for path in core.glob(pattern)}
                   | {path for folder in INCLUDES for path in (core / folder).glob("*.hpp")})
    digest = sha256()
    for path in files:
        digest.update(path.relative_to(core).as_posix().encode() + b"\0")
        digest.update(sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest())
    return digest.hexdigest()


@cache
def build():
    if fingerprint(CORE) != DIGEST:
        raise RuntimeError(f"Check out {REVISION} under vendor/openSYDE")
    probe = ROOT / "bin/opensyde-probe"
    probe.parent.mkdir(exist_ok=True)
    subprocess.run(["g++", "-std=c++17", "-ffunction-sections", "-fdata-sections",
                    "-Wl,--gc-sections", "-pthread", *["-I" + folder for folder in INCLUDES],
                    str(ROOT / "opensyde_probe.cpp"),
                    *[str(p) for pattern in SOURCES for p in sorted(CORE.glob(pattern))],
                    "-o", str(probe)], cwd=CORE, check=True, timeout=180)
    return probe


def parse(output, addresses):
    rows = {}
    for line in output.splitlines():
        index, sub, child, dtype, pdo, name, initial, parameter = line.split("\t")
        key = f"{int(index):04X}:{int(sub):02X}"
        if key not in addresses:
            continue
        if key in rows or child not in ("0", "1") or pdo not in ("0", "1"):
            raise ValueError("Invalid native probe record")
        label = bytes.fromhex(name)
        try:
            text = label.decode("utf-8")
        except UnicodeDecodeError:
            text = label.decode("latin-1")
        rows[key] = dict(name=text, name_bytes=name, type=int(dtype), pdo=pdo == "1",
                         subobject=child == "1", initial=bytes.fromhex(initial).decode("ascii"),
                         parameter=bytes.fromhex(parameter).decode("ascii"))
    return rows
