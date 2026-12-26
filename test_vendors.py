"""Offline checks. No CODESYS or vendor software is launched here."""
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

from jsonschema import ValidationError

import codesys_probe
import vendors


class VendorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The CI artifact contains the reproducible plan, never the fake responses.
        cls.plan = vendors.prepare()

    def test_catalog_guards(self):
        for key, value in [("sources", ["missing"]), ("sources", []),
                           ("status", "automated"), ("sources", ["br-guide"])]:
            data = vendors.catalog()
            data["targets"]["epec-multitool"]["rules"][0][key] = value
            with self.subTest(value=value), self.assertRaises((ValueError, ValidationError)):
                vendors.catalog(data)
        with self.assertRaises(ValueError):
            vendors.strict_json('{"id":1,"id":2}')

    def test_documentation_does_not_imply_compatibility(self):
        cases = self.plan["cases"]
        self.assertEqual(len(cases), 27)
        for case in cases.values():
            self.assertEqual(len(case["targets"]), 8)
            for target in case["targets"].values():
                self.assertEqual(target["outcome"], "untested")
        targets = cases["remap.dcf"]["targets"]
        self.assertEqual(targets["br-netx"]["rules"], ["BR-004"])
        self.assertEqual(targets["br-software"]["rules"], ["BR-001"])
        self.assertEqual(targets["stw-opensyde"]["rules"], ["STW-001"])
        self.assertEqual(targets["codesys"]["rules"], ["CDS-001", "CDS-003"])
        self.assertEqual(cases["base.eds"]["targets"]["stw-opensyde"]["rules"],
                         ["STW-001", "STW-002"])

    def test_new_vendor_evidence_boundaries(self):
        data = vendors.catalog()
        for key in ("siemens-et200sp", "beckhoff-el6751", "schneider-machine-expert"):
            eds, other, dcf = data["targets"][key]["rules"]
            self.assertEqual(self.plan["cases"]["base.eds"]["targets"][key]["rules"],
                             [eds["id"], other["id"]])
            self.assertEqual(dcf["status"], "unknown")
            self.assertEqual(self.plan["cases"]["zero.dcf"]["targets"][key]["rules"], [dcf["id"]])
        data["targets"]["beckhoff-el6751"]["rules"][0]["status"] = "documented"
        with self.assertRaises(ValueError):
            vendors.catalog(data)

    def test_marker_only_on_referenced_eds_arrays(self):
        marked = set()
        for name, case in self.plan["cases"].items():
            original = (vendors.OUT / "inputs" / name).read_bytes()
            self.assertEqual(sha256(original).hexdigest(), case["sha256"])
            row = case["targets"]["epec-multitool"]
            if "variant" not in row:
                self.assertNotIn("EPEC-002", row["rules"])
                continue
            marked.add(name)
            marked_bytes = (vendors.OUT / row["variant"]["path"]).read_bytes()
            self.assertEqual(marked_bytes, original.replace(
                b"[2000]\r\n", b";@EPEC_MULTITOOL_ARRAYOF_VARIABLES\r\n[2000]\r\n"))
            self.assertEqual(sha256(marked_bytes).hexdigest(), row["variant"]["sha256"])
        self.assertEqual(marked, {"full-pdo.eds", "tpdo.eds", "rpdo.eds", "extended.eds", "disabled.eds"})

    def test_epec_variants_retain_mapping_in_six_reference_importers(self):
        for name, _, expected in vendors.interop.cases():
            case = self.plan["cases"][name]
            variant = case["targets"]["epec-multitool"].get("variant")
            if not variant:
                continue
            for tool in vendors.interop.TOOLS:
                with self.subTest(fixture=name, tool=tool):
                    row = vendors.interop.observe(tool, vendors.OUT / variant["path"], expected)
                    self.assertEqual(row["status"], "partial" if tool == "opensyde" else "match", row)

    def test_dcf_zero_active_slots(self):
        od = {"1A00:00": dict(initial=1, parameter=0),
              "1A00:01": dict(initial=0x20000110), "2000:01": dict(kind=8)}
        self.assertEqual(vendors.mapped_arrays(od), [])

    def test_manual_evidence_scope_and_hash(self):
        case = self.plan["cases"]["tpdo.eds"]
        row = dict(schema=1, target="epec-multitool", version="test", profile="example",
                   method="verified", scope="import", fixture="tpdo.eds", outcome="imported",
                   sha256=case["targets"]["epec-multitool"]["variant"]["sha256"],
                   utc="2026-12-25T10:00:00Z", details={"setting": False}, reference="test-only")
        vendors.check_evidence(row, self.plan)
        for invalid in [dict(sha256="0" * 64), dict(target="br-netx"), dict(version=""),
                        dict(reference=""), dict(outcome="match"), dict(target="missing")]:
            with self.subTest(invalid=invalid), self.assertRaises((ValueError, ValidationError)):
                vendors.check_evidence(row | invalid, self.plan)

    def test_dry_run_and_dcf_opt_in(self):
        with patch("sys.argv", ["vendors.py", "codesys", "--fixture", "base.eds"]), \
                patch("vendors.run_one") as launch:
            self.assertEqual(vendors.main(), 0)
            launch.assert_not_called()
        with patch("sys.argv", ["vendors.py", "codesys", "--fixture", "zero.dcf"]), \
                patch("sys.stderr"), self.assertRaises(SystemExit) as exc:
            vendors.main()
        self.assertEqual(exc.exception.code, 2)

    def test_launcher_correlates_response_and_requires_readback(self):
        def simulate(cmd, cwd, env, **kwargs):
            self.assertIn("--noUI", cmd)
            self.assertEqual(cmd[1], "--profile=Mock IDE")
            request = vendors.load(Path(env["CANOPEN_INTEROP_REQUEST"]))
            reply = dict(request, readback=True, outcome="imported", version="test",
                         device_id="mock", cleanup_ok=True, converter=codesys_probe.CONVERTER)
            vendors.save(cwd / "response.json", reply | change)
            return Obj(stdout=b"", stderr=b"", returncode=0)

        for change in [{}, {"readback": False}, {"source": "other"}, {"sha256": "0" * 64}]:
            with self.subTest(change=change), tempfile.TemporaryDirectory() as work:
                args = ("fake.exe", "Mock IDE", "base.eds", self.plan, Path(work), simulate)
                if change:
                    with self.assertRaises(ValueError):
                        vendors.run_one(*args)
                    self.assertFalse((Path(work) / "base.eds/evidence.json").exists())
                else:
                    self.assertEqual(vendors.run_one(*args)["outcome"], "imported")

    def test_timeout_creates_failure_without_evidence(self):
        def timeout(*args, **kwargs):
            raise subprocess.TimeoutExpired("fake", 180)
        with tempfile.TemporaryDirectory() as work:
            with self.assertRaises(RuntimeError):
                vendors.run_one("fake", "test", "base.eds", self.plan, Path(work), timeout)
            self.assertTrue((Path(work) / "base.eds/failure.json").is_file())
            self.assertFalse((Path(work) / "base.eds/evidence.json").exists())


class Sources(list):
    def add(self, name, location_url):
        source = Obj(name=name, is_internal=False, location_url=location_url)
        self.append(source)
        return source

    def remove(self, source):
        super().remove(source)


class ProbeTests(unittest.TestCase):
    def simulate(self, bad_identity=False, failure=False, cleanup=False):
        sources = Sources([Obj(name="existing", is_internal=True)])
        if cleanup:
            sources.remove = lambda source: None
        devices = []
        messages = []

        def convert(path, source, converter_factory_guid, save_device_cache):
            self.assertIs(source, sources[-1])
            self.assertEqual(converter_factory_guid, codesys_probe.CONVERTER)
            messages.append(Obj(text="test diagnostic", severity="Warning"))
            if failure:
                raise RuntimeError("no converter")
            devices.append(Obj(device_id="abc", connectors=[], device_info=Obj(name="N", vendor="V")))
            return "other" if bad_identity else "abc"

        repo = Obj(sources=sources, get_all_devices=lambda name, source: devices, import_device=convert)
        host = Obj(get_message_categories=lambda: [1], get_message_objects=lambda category: messages)
        row = codesys_probe.probe(repo, host, "fake", "isolated", "test", codesys_probe.CONVERTER)
        self.assertEqual(sources[0].name, "existing")
        self.assertEqual(len(sources), 2 if cleanup else 1)
        self.assertEqual(row["messages"][0]["text"], "test diagnostic")
        return row

    def test_readback_and_cleanup(self):
        self.assertEqual(self.simulate()["outcome"], "imported")
        self.assertEqual(self.simulate(bad_identity=True)["outcome"], "inconclusive")
        self.assertEqual(self.simulate(failure=True)["outcome"], "inconclusive")
        self.assertEqual(self.simulate(cleanup=True)["outcome"], "error")

    def test_no_default_source_fallback(self):
        sources = Sources()
        sources.add = lambda **kwargs: None
        repo = Obj(sources=sources)
        row = codesys_probe.probe(repo, Obj(get_message_categories=lambda: []),
                                  "fake", "isolated", "test", codesys_probe.CONVERTER)
        self.assertEqual(row["outcome"], "error")
        self.assertIn("isolated", row["reason"])
