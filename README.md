# CANopen interoperability

How do different importers interpret the same EDS or DCF bytes? This repository
runs synthetic fixtures through four import paths and records what each one read.
The first experiment compares object `0x2000:00` at node ID 17. It needs no CAN
hardware and sends no frames.

| Key | Import path | Version |
|---|---|---|
| python | [python-canopen](https://github.com/canopen-python/canopen) · import_od | 2.4.1 |
| lely | [Lely dcf-tools](https://gitlab.com/lely_industries/lely-core) · parse_file, lint, Device | 2.4.2 |
| cankit | [CanKit.Pro](https://github.com/dborgards/CanKit.Pro) · CanOpenDeviceDescription.Load | 1.8.0 |
| editor | [CANopenEditor](https://github.com/CANopenNode/CANopenEditor) · libEDSsharp.Loadfile | 4.2.3 |

These results apply to the listed import paths. GUI behavior, CANopenNode
firmware, the Lely C stack and device conformance require separate tests.

## Reproduce on Linux

Use Git, Python 3.12 with a UTF-8 environment and .NET SDK 10.0.101. Run from
the repository root. CANopenEditor needs its Git tags during the build.

```sh
git clone --branch v4.2.3 https://github.com/CANopenNode/CANopenEditor.git vendor/CANopenEditor
git -C vendor/CANopenEditor checkout --detach c1071ab3197f9bbf718123ec5bbabf449b2f7bab
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
dotnet build Probe.csproj -p:BuildNet8=true
PYTHONUTF8=1 python -m unittest -v
```

For exploration run `python interop.py`. The runner fails on infrastructure errors
or a failed baseline. The regression tests additionally check every expected
outcome, including known import failures. Review changes in either direction
when upgrading a dependency.

## Reading the evidence

Each run creates deterministic CRLF files from [base.eds](base.eds) under
`results/fixtures/`, a Markdown matrix and `results/evidence.json` with
SHA-256 hashes, raw fields, warnings and normalized observations. The
[workflow](https://github.com/busandtrace/canopen-interop/actions) publishes these together as `interop-evidence`.

A match covers the parameter name, CANopen data type, PDO mapping flag,
default and optional configured value. Missing and zero are distinct.
For numeric comparison the runner parses decimal and hexadecimal strings
and resolves the tested `$NODEID+offset` form. Check the raw values to see
whether a parser returned an expression or a number. The PDO case tests
the flag only. The DCF cases retain the default and inspect ParameterValue
separately. They do not test a configuration download.

## First observations

Linux with Python UTF-8 mode produced the following results. Each cell covers
only the fields above. An import error means the tested path could not supply
the observation. A difference means it returned a different value.

| Fixture | python | lely | cankit | editor |
|---|---|---|---|---|
| base.eds | match | match | match | match |
| hex.eds | match | match | match | match |
| signed.eds | match | match | match | match |
| u24.eds | match | match | match | match |
| node.eds | match | match | match | match |
| pdo.eds | match | match | match | match |
| utf8.eds | match | match | match | match |
| bom.eds | import-error | import-error | match | match |
| latin1.eds | import-error | import-error | match | different |
| zero.dcf | match | match | match | match |
| override.dcf | match | match | match | match |

For UTF-8 with a BOM both Python paths failed to recognize the first section.
For Latin-1 they raised decoding errors. CANopenEditor returned a replacement
character instead of the initial Ö in Öldruck. CanKit.Pro reported its
ISO-8859-1 fallback. These observations are specific to the selected environment.
