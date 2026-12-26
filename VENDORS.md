# Vendor import tests

The [catalog](vendor-profiles.json) tracks research separately from the
[measured parser profiles](profiles.json). Its eight paths are **untested in
the vendor tools**. A documented file extension does not establish that
a particular device, object dictionary or PDO layout imports correctly.

## Prepare a reproducible test pack

From the repository root, use Python 3.12 and install the dependencies in a
virtual environment. No Windows IDE or .NET SDK is needed to prepare the pack.

```sh
python -m pip install -r requirements.txt
python vendors.py plan
python vendors.py codesys --fixture tpdo.eds
```

The last command is a dry run. The same plan is included in the CI artifact
under `vendors/`. The local `results/vendors/` folder contains the following.

- `plan.json` links the reviewed input hashes, rule IDs and sources. Every
  outcome starts as `untested`. Plans and measurements are independent.
- `inputs/` holds all 27 original synthetic EDS and DCF files.
- `epec-multitool/` holds five optional EDS variants with separate hashes.
  The generator follows the declared mapping count and target subindices.
  A mapping flag alone does not trigger a variant. A disabled PDO still has
  a declared mapping. This is a fixture generator, not an arbitrary EDS editor.

## Research and test procedures

The source IDs in the catalog resolve to URLs and sections. A null product
version means that the evidence did not establish a version range. A version
on an individual rule narrows that rule only. Check it before drawing a
conclusion. All runs must record the actual version, profile and settings.

| Target | Evidence and scope | First test |
|---|---|---|
| Epec MultiTool Creator | [Import guide](https://extranet.epec.fi/Public/Manuals/MultiToolWebhelp/ProjectTopics/7_3_Load_EDS_Load_DCF.htm) and [mapping workaround](https://extranet.epec.fi/Public/Manuals/MultiToolWebhelp/ProjectTopics/topic200094.htm) | Select the same CAN channel in a fresh copy of the configuration for each import. Existing OD and PDO configuration can be overwritten. |
| B&R Automation Studio, software master | [Community guide, example 2](https://community.br-automation.com/t/how-to-trace-description-guide-canopen/4929) and [X90 discussion](https://community.br-automation.com/t/x90-canopen-device-not-able-to-connect-to-can-interface/7769) | Import as a fieldbus device. Record the interface, successful attachment and mapped channels separately. Compare the EDS with the DCF. |
| B&R Automation Studio, NetX | [Community guide, example 1](https://community.br-automation.com/t/how-to-trace-description-guide-canopen/4929) | Try the DTM import on X20IF1041-1. The published example uses an X20IF1043-1 slave. DCF handling remains unknown for this path. |
| STW openSYDE | [File formats](https://www.stw-technic.com/software-tools) and [v1.78r0 release notes](https://stwtechnic.freshdesk.com/support/solutions/articles/6000279637-opensyde-v1-78r0) | Start with base.eds and record.eds, then compact.eds and remap.dcf. Capture index diagnostics and the actual channel order. The release note gives no detailed acceptance criteria. |
| CODESYS Development System | [Installation dialog](https://content.helpme-codesys.com/en/CODESYS%20Development%20System/_cds_cmd_device_repository.html) and [scripting API](https://content.helpme-codesys.com/en/ScriptingEngine/ScriptDeviceRepository.html) | Verify a baseline EDS before attempting the optional DCF path. |
| Siemens TIA Portal, ET 200SP CM CAN | [Equipment manual](https://support.industry.siemens.com/cs/attachments/109778981/et200sp_cm_can_manual-en_US_en-US.pdf#page=84) | Import into a new test node. Record CM firmware before reimport. |
| Beckhoff TwinCAT, EL6751 | [SICK example](https://www.sick.com/media/docs/3/93/193/operating_instructions_ahs_ahm36_canopen_ahs_ahm36_canopen_inox_absolute_encoder_en_im0055193.pdf#page=85) and [PDO settings](https://infosys.beckhoff.com/content/1033/el6751/2519203979.html) | Check the offline dictionary separately from the configured PDOs. |
| Schneider Electric Machine Expert | [PacDrive example](https://www.nilab.at/dokuwiki/lib/exe/fetch.php?media=integrated_drive_motors%3Aapplication_note_ecostruxure_machineexpert.pdf#page=6) and [M241 guide](https://download.se.com/files?p_Doc_Ref=EIO0000003059&p_File_Name=M241-Programming-Guide-EN-EIO0000003059-11.pdf&p_enDocType=User+guide#page=175) | Check device installation. Apply M241 network budgets only to the matching controller. |

DCF handling remains unknown for these three paths. The openSYDE Core probe
in the parser matrix measures the library independently of the STW desktop tool.

### Epec comparison

Use `tpdo.eds` and `rpdo.eds` first. Compare three independent runs.

1. Import the original with array conversion enabled.
2. Disable the conversion setting identified by EPEC-002 and reimport the original.
3. Re-enable the setting and import the corresponding marked copy.

Record the input hash and setting. Check that the two 16-bit slots still
reference `2000:01` and `2000:02` in that order. Capture changes to the count,
names and offsets. The marker is a documented workaround for this tool. Its
effect inside MultiTool Creator remains unmeasured. CI checks the marked
files against the same expected fields in the four reference importers.

## CODESYS adapter

Use a disposable Windows test profile with the Scripting package and CANbus
converter installed. Close other IDE instances. Set the PowerShell variables
to the installed executable and the exact installed profile name.

```powershell
$exe = Read-Host "Full path to CODESYS.exe"
$profile = Read-Host "Installed CODESYS profile name"
python vendors.py codesys --exe $exe --profile $profile --fixture base.eds --execute
```

Omit `--fixture` for the EDS suite or repeat it to select several files.
Add `--include-dcf` for experimental DCF attempts. The command line
[starts a headless script](https://content.helpme-codesys.com/en/CODESYS%20Development%20System/_cds_commandline.html)
for each input. Execution changes the IDE repository source list temporarily.
There is no project download, PLC connection or bus traffic.

- Each run uses a unique local source. The adapter checks that it is empty,
  imports with the CANbus converter and reads the device ID back from the
  same source. The suite deliberately reuses device identities. No default
  source is used. A missing or ambiguous readback is inconclusive.
- The script records new IDE messages, device metadata and available connector
  parameter identifiers. These identifiers have no assumed OD address mapping.
  An `imported` result only confirms repository registration and readback.
  It cannot establish OD fidelity, runtime compatibility or PDO behavior.
- The script unregisters its own source on exit. On a timeout or interrupted
  run inspect the unique source named in `request.json` before retrying.
  Keep the run directory until the source has been detached. A missing
  response or failed cleanup never counts as a successful import.
- Inspect `results/vendors/runs/<run>/<fixture>/` for request, response,
  stdout, stderr and the validated evidence or failure record. Reports may
  contain local paths and diagnostic text. Review them before sharing.
  The launcher returns nonzero on incomplete or failed runs.

## Evidence contract

[Catalog schema](vendor-profiles.schema.json) and
[observation schema](vendor-evidence.schema.json) are versioned independently.
The catalog uses `documented` for vendor publications, `reported` for community
guidance and `unknown` for an unresolved path. It cannot declare a test pass.

A measurement records `automated` or `verified` (manual with a reference).
For manual observations supply a UTC timestamp, the actual profile, exact
fixture name and SHA-256 from the plan, and a traceable reference to the
saved log, export or screenshot. Include the relevant settings in `details`.
Use the marker copy's own hash for an Epec variant. Keep one record per scope.
For `dictionary` or `pdo` comparisons include the selected `expected` and
`observed` fields as objects. For `import` report only the import result.
Validate a record with `python vendors.py validate path/to/evidence.json`.
Validation checks structure and consistency, not the authenticity of a report.
Neither command modifies the checked-in profiles.
