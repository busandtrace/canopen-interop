"""Regression checks for the pinned Linux UTF-8 environment."""
import hashlib
import json
import unittest
from unittest.mock import patch

import interop


class InteropTests(unittest.TestCase):
    def test_normalization(self):
        for value in (42, "42", "0x2a", "$NODEID+25"):
            self.assertEqual(interop.number(value), 42)
        self.assertEqual(interop.number("0"), 0)
        self.assertIsNone(interop.number(""))

    def test_missing_tool_is_an_error(self):
        with patch("interop.read", side_effect=FileNotFoundError("missing")):
            row = interop.observe("editor", interop.ROOT / "base.eds", {})
            self.assertEqual(row["status"], "error")

    def test_missing_is_distinct_from_null_and_zero(self):
        expected = {"2000:00": {"parameter": None}, "2000:01": {"initial": 0}}
        actual = {"2000:00": {}}
        self.assertEqual(interop.differences(expected, actual),
                         ["2000:00.parameter", "2000:01.missing"])

    def test_zero_disables_mapping_without_falling_back_to_default(self):
        rows = {"1800:01": {"initial": 401, "parameter": None},
                "1800:02": {"initial": 255, "parameter": 0},
                "1A00:00": {"initial": 2, "parameter": 0}}
        layout = interop.pdo_layout(rows, 0x1800)
        self.assertEqual(layout["slots"], [])
        self.assertEqual(layout["transmission_type"], 0)


class ImportMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.exit_code = interop.main()
        cls.report = json.loads((interop.OUT / "evidence.json").read_text(encoding="utf-8"))
        cls.fixtures = cls.report["fixtures"]

    def test_pinned_matrix(self):
        self.assertEqual(self.exit_code, 0)
        self.assertEqual(len(self.fixtures), 27)
        expected = {
            ("bom.eds", "python"): "import-error",
            ("bom.eds", "lely"): "import-error",
            ("latin1.eds", "python"): "import-error",
            ("latin1.eds", "lely"): "import-error",
            ("latin1.eds", "editor"): "different",
            ("compact.eds", "python"): "different",
            ("compact.eds", "editor"): "different",
            ("compact.eds", "opensyde"): "different",
            ("module.eds", "python"): "partial",
            ("srdo.eds", "python"): "partial",
            ("srdo.eds", "editor"): "partial",
            **{(name, "lely"): "import-error" for name in
               ("srdo.eds", "module.eds", "visible.eds", "real32.eds")},
            **{(name, "objdictgen"): "import-error" for name in
               ("latin1.eds", "compact.eds", "zero.dcf", "override.dcf",
                "remap.dcf", "srdo.eds", "module.eds")},
        }
        for name, fixture in self.fixtures.items():
            rows = fixture["observations"]
            self.assertEqual(set(rows), {"python", "lely", "editor", "cankit", "opensyde", "objdictgen"})
            for tool, row in rows.items():
                with self.subTest(case=name, parser=tool):
                    default = "partial" if tool == "opensyde" and name not in (
                        "domain.eds", "octets.eds", "visible.eds", "real32.eds", "u64.eds") else "match"
                    self.assertEqual(row["status"], expected.get((name, tool), default), row)

    def test_encoding_details(self):
        rows = self.fixtures["latin1.eds"]["observations"]
        self.assertEqual(rows["editor"]["raw"]["2000:00"]["name"], "\ufffdldruck")
        for tool in ("python", "lely"):
            self.assertIn("decode", rows[tool]["detail"])
            self.assertIn("section headers", self.fixtures["bom.eds"]["observations"][tool]["detail"])

    def test_compact_fields(self):
        rows = self.fixtures["compact.eds"]["observations"]
        self.assertEqual(rows["python"]["differences"], ["2000:00.initial"])
        self.assertEqual(rows["editor"]["differences"],
                         [f"2000:0{sub}.{field}" for sub in (1, 2)
                          for field in ("name", "initial", "pdo")])
        self.assertEqual(rows["editor"]["raw"]["2000:02"]["name"], "Channels02")

    def test_layouts_from_imported_values(self):
        for filename, direction, identifier, enabled, extended, targets in [
            ("tpdo.eds", "TX", 0x191, True, False, [1, 2]),
            ("rpdo.eds", "RX", 0x211, True, False, [1, 2]),
            ("disabled.eds", "TX", 0x191, False, False, [1, 2]),
            ("extended.eds", "TX", 0x1ABCDE, True, True, [1, 2]),
            ("full-pdo.eds", "TX", 0x191, True, False, [1, 2, 3, 4]),
            ("remap.dcf", "TX", 0x321, True, False, [2, 1]),
        ]:
            for tool, row in self.fixtures[filename]["observations"].items():
                with self.subTest(case=filename, parser=tool):
                    if tool == "objdictgen" and filename == "remap.dcf":
                        self.assertNotIn("derived_pdo", row)
                        continue
                    slots = [dict(target=f"2000:0{sub}", offset=i * 16, bits=16)
                             for i, sub in enumerate(targets)]
                    self.assertEqual(row["derived_pdo"],
                                     dict(direction=direction, can_id=identifier, enabled=enabled,
                                          extended=extended, transmission_type=255,
                                          bits=16 * len(targets), slots=slots))

    def test_core_boundary(self):
        rows = self.fixtures["compact.eds"]["observations"]
        self.assertIn("2000:02.missing", rows["opensyde"]["differences"])
        row = self.fixtures["latin1.eds"]["observations"]["opensyde"]
        self.assertEqual(row["unobserved"], ["2000:00.kind"])
        self.assertEqual(row["raw"]["2000:00"]["name_bytes"], "Öldruck".encode("latin-1").hex())

    def test_extended_readback(self):
        for tool in interop.TOOLS:
            self.assertEqual(self.fixtures["octets.eds"]["observations"][tool]["observed"]
                             ["2000:00"]["initial"], "00a5ff10")
        for tool in ("cankit", "editor"):
            row = self.fixtures["module.eds"]["observations"][tool]
            self.assertEqual(row["observed"]["M1:2100"]["initial"], 250)
        rows = self.fixtures["srdo.eds"]["observations"]
        self.assertEqual(rows["cankit"]["observed"]["2000:00"]["inverse"], 0x200100)
        for tool in ("python", "cankit", "editor", "opensyde"):
            self.assertEqual(rows[tool]["derived_srdo"], dict(
                normal="2000:00", inverse="2001:00", bits=16, equal_widths=True, complementary=True))

    def test_malformed_inputs_are_isolated(self):
        cases = json.loads((interop.OUT / "negative.json").read_text())["fixtures"]
        rejected = {"missing-index.eds": {"lely", "opensyde"},
                    "duplicate.eds": {"python", "lely", "objdictgen"},
                    "bad-type.eds": {"python", "objdictgen"},
                    "bad-srdo.eds": {"lely", "objdictgen"}}
        self.assertEqual(set(cases), set(rejected))
        for name, case in cases.items():
            self.assertNotIn(name, self.fixtures)
            self.assertEqual(case["sha256"], hashlib.sha256((interop.OUT / "negative" / name).read_bytes()).hexdigest())
            for tool in interop.TOOLS:
                row = case["observations"][tool]
                expected = "rejected" if tool in rejected[name] else "accepted"
                if name == "bad-type.eds" and tool == "lely":
                    expected = "parser-exception"
                self.assertEqual(row["status"], expected, (name, tool, row))
                if name == "bad-srdo.eds" and expected == "accepted":
                    self.assertFalse(row["derived_srdo"]["equal_widths"])

    def test_published_profiles_and_readme(self):
        baseline = json.loads((interop.ROOT / "profiles.json").read_text(encoding="utf-8"))
        produced = json.loads((interop.OUT / "profiles.json").read_text(encoding="utf-8"))
        # Record the exact patch version in each artifact, allow fixes within Python 3.12.
        for profile in (baseline, produced):
            profile["python"] = profile["python"].rsplit(".", 1)[0]
        self.assertEqual(baseline, produced)
        matrix = (interop.OUT / "matrix.md").read_text(encoding="utf-8")
        self.assertIn(matrix, (interop.ROOT / "README.md").read_text(encoding="utf-8"))

    def test_profiles_reference_the_exact_evidence(self):
        profile = json.loads((interop.OUT / "profiles.json").read_text(encoding="utf-8"))
        self.assertEqual(profile["evidence_schema"], 2)
        self.assertEqual(profile["schema"], 1)
        self.assertEqual(set(profile["targets"]), set(interop.TOOLS))
        self.assertEqual(set(profile["fixtures"]), set(self.fixtures))
        for name, fixture in self.fixtures.items():
            data = (interop.OUT / "fixtures" / name).read_bytes()
            self.assertEqual(hashlib.sha256(data).hexdigest(), profile["fixtures"][name])
            for tool, row in fixture["observations"].items():
                target = profile["targets"][tool]
                self.assertEqual(target["version"], interop.TOOLS[tool])
                self.assertEqual(target["observations"][name]["status"], row["status"])
                self.assertEqual(target["observations"][name]["differences"], row.get("differences", []))
