# CANopen interoperability

How do different importers interpret the same EDS or DCF bytes? This repository
runs synthetic fixtures through six import paths and records what each one read.
The suite probes scalar values, arrays, records, modules, PDO and SRDO entries at node ID 17.
It runs offline and sends no CAN frames. [View the matrix](#observations) or
[read the target profiles](profiles.json).

| Key | Import path | Version |
|---|---|---|
| python | [python-canopen](https://github.com/canopen-python/canopen) · import_od | 2.4.1 |
| lely | [Lely dcf-tools](https://gitlab.com/lely_industries/lely-core) · parse_file, lint, Device | 2.4.2 |
| cankit | [CanKit.Pro](https://github.com/dborgards/CanKit.Pro) · CanOpenDeviceDescription.Load | 1.8.0 |
| editor | [CANopenEditor](https://github.com/CANopenNode/CANopenEditor) · libEDSsharp.Loadfile | 4.2.3 |
| opensyde | [STW openSYDE Core](https://github.com/openSYDE/openSYDE/tree/7bf726228cb07ddbae67ae53a5361f8bfc26412d) · C_OscCanOpenObjectDictionary::LoadFromFile | 7bf7262 |
| objdictgen | [objdictgen](https://pypi.org/project/objdictgen/3.5.5/) · eds_utils.parse_eds_file | 3.5.5 |

These results apply to the listed import paths. GUI behavior, CANopenNode
firmware, the Lely C stack and device conformance require separate tests.

## Vendor import plans

[Prepare the vendor test pack](VENDORS.md) for Epec MultiTool Creator,
B&R Automation Studio (software and NetX masters), STW openSYDE, CODESYS,
Siemens ET 200SP CM CAN, Beckhoff EL6751 and Schneider Machine Expert.
The [research catalog](vendor-profiles.json) links each rule to its source
or records the gap. These eight IDE paths have no measured results yet.
CI checks the plan and the CODESYS adapter with test doubles. A live run
requires a Windows CODESYS installation and explicit execution.

## Reproduce on Linux

Use Git, g++ with C++17 support, Python 3.12 with a UTF-8 environment and .NET SDK 10.0.101. Run from
the repository root. CANopenEditor needs its Git tags during the build.

```sh
git clone --branch v4.2.3 https://github.com/CANopenNode/CANopenEditor.git vendor/CANopenEditor
git -C vendor/CANopenEditor checkout --detach c1071ab3197f9bbf718123ec5bbabf449b2f7bab
git clone --filter=blob:none --sparse https://github.com/openSYDE/openSYDE.git vendor/openSYDE
git -C vendor/openSYDE sparse-checkout set opensyde_tool/libs/opensyde_core
git -C vendor/openSYDE checkout --detach 7bf726228cb07ddbae67ae53a5361f8bfc26412d
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
dotnet build Probe.csproj -p:BuildNet8=true
PYTHONUTF8=1 python -m unittest -v
```

For exploration run `python interop.py`. The runner fails on infrastructure errors
or a failed baseline. The regression tests additionally check every expected
outcome, including known import failures. Review changes in either direction
when upgrading a dependency. Once reviewed, refresh the checked-in
`profiles.json` from `results/profiles.json` and update the table below from
`results/matrix.md`. CI checks both against the current run.

## Reading the evidence

Each run creates deterministic CRLF files from [base.eds](base.eds) under
`results/fixtures/`, a Markdown matrix and `results/evidence.json` with
SHA-256 hashes, raw fields, warnings and normalized observations. The
[workflow](https://github.com/busandtrace/canopen-interop/actions) publishes these together as `interop-evidence`.

### What is compared

The scalar cases check the name, object type, CANopen data type, mapping flag,
default and optional configured value at `2000:00`. The structured cases query
specific subindices, including those an importer creates on demand. The
`expected` map lists the fields checked for each address. Missing, null and
zero are distinct. A match means those fields agree after normalization.

The runner converts decimal and hexadecimal strings and resolves the tested
`$NODEID+offset` form. Check the raw values for the original representation.
The PDO cases inspect communication and mapping objects at `1400/1600` or
`1800/1A00`, along with the mapped channels. For matching values the runner
derives the direction, CAN ID, enable bit, frame format, transmission type,
ordered targets, bit offsets and payload length. The 64-bit case maps four
16-bit channels. In `remap.dcf` the configured values change the CAN ID from
`0x191` to `0x321` and reverse two channels. These checks cover dictionary
contents. They make no claim about live PDO traffic or device downloads.

### Coverage and limits

A `partial` result means the available fields agreed and `unobserved` lists
the remaining checks. openSYDE Core exposes subobjects but no OD ObjectType
in this API. Its name bytes are recorded in hex and displayed as UTF-8 with
a Latin-1 fallback. The probe builds locally from the pinned upstream sources
after checking the source fingerprint. Neither Core sources nor its binary
are distributed in this project's test artifacts.

- `srdo.eds` checks 1301h and 1381h, a normal/inverse pair of 16-bit targets
  and complementary defaults. Only the CanKit adapter also reads SRDOMapping
  and InvertedSRAD. No timing, runtime inversion, configuration signature
  or safety qualification is tested.
- `module.eds` checks a module and its fixed object separately from the main
  OD. CanKit and libEDSsharp expose this through their module APIs.
- DOMAIN checks the declaration only. OCTET_STRING checks four bytes including
  a leading zero. The other cases check VISIBLE_STRING, REAL32 and UNSIGNED64.
  A readback error counts as an import error, including Lely's unquoted
  visible string. objdictgen runs its EDS reader on the same DCF inputs.
- `results/negative.json` records four separate malformed files under
  `results/negative/`. An accepted file can still have warnings or missing
  entries. A rejection may concern another field. For example Lely and
  objdictgen already reject the original SRDO case. The unequal widths
  are checked independently for every importer returning both slots.
  Lely lint raises an internal exception for the invalid type. The suite
  tracks this separately from rejection and fails on unexpected runner errors.

### Consuming the results

- [profiles.json](profiles.json) is a reviewed Linux UTF-8 snapshot (schema 1).
  Look up a target by key, check its version and read its observations by fixture.
  The SHA-256 values identify the inputs. Treat untested combinations as unknown.
- The artifact's `evidence.json` uses schema 2. Compared with schema 1,
  `expected`, `raw` and `observed` are now keyed by `INDEX:SUB` in hexadecimal.
  The `differences` list names changed fields. A missing address ends in
  `.missing`. The optional `derived_pdo` is computed by this suite.
- A parser error is recorded as `import-error`. A successful import with a
  differing field is `different`. Unexpected runner failures are `error` and
  fail the run. Each profile describes only the tested inputs.

## Observations

| Fixture | python | lely | cankit | editor | opensyde | objdictgen |
|---|---|---|---|---|---|---|
| base.eds | match | match | match | match | partial | match |
| hex.eds | match | match | match | match | partial | match |
| signed.eds | match | match | match | match | partial | match |
| u24.eds | match | match | match | match | partial | match |
| node.eds | match | match | match | match | partial | match |
| pdo.eds | match | match | match | match | partial | match |
| utf8.eds | match | match | match | match | partial | match |
| bom.eds | import-error | import-error | match | match | partial | match |
| latin1.eds | import-error | import-error | match | different | partial | import-error |
| zero.dcf | match | match | match | match | partial | import-error |
| override.dcf | match | match | match | match | partial | import-error |
| array.eds | match | match | match | match | partial | match |
| record.eds | match | match | match | match | partial | match |
| compact.eds | different | match | match | different | different | import-error |
| tpdo.eds | match | match | match | match | partial | match |
| rpdo.eds | match | match | match | match | partial | match |
| disabled.eds | match | match | match | match | partial | match |
| extended.eds | match | match | match | match | partial | match |
| full-pdo.eds | match | match | match | match | partial | match |
| remap.dcf | match | match | match | match | partial | import-error |
| srdo.eds | partial | import-error | match | partial | partial | import-error |
| module.eds | partial | import-error | match | match | partial | import-error |
| domain.eds | match | match | match | match | match | match |
| octets.eds | match | match | match | match | match | match |
| visible.eds | match | import-error | match | match | match | match |
| real32.eds | match | import-error | match | match | match | match |
| u64.eds | match | match | match | match | match | match |

For UTF-8 with a BOM python-canopen and Lely failed to recognize the first section.
For Latin-1 they raised decoding errors. CANopenEditor returned a replacement
character instead of the initial Ö in Öldruck. CanKit.Pro reported its
ISO-8859-1 fallback. These observations are specific to the selected environment.

For `compact.eds`, python-canopen returned no default for subindex zero.
CANopenEditor generated `Channels01` and `Channels02` instead of the supplied
names, returned empty defaults and cleared both mapping flags. The explicit
array preserved all fields tested.

## License

[MIT](LICENSE) © 2026 Dietmar Borgards. Third-party dependencies retain their
own licenses.
