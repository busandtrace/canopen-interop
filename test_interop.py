"""Regression checks for the pinned Linux UTF-8 environment."""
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

    def test_pinned_matrix(self):
        self.assertEqual(interop.main(), 0)
        report = json.loads((interop.OUT / "evidence.json").read_text(encoding="utf-8"))
        self.assertEqual(len(report["fixtures"]), 11)
        expected = {
            ("bom.eds", "python"): "import-error",
            ("bom.eds", "lely"): "import-error",
            ("latin1.eds", "python"): "import-error",
            ("latin1.eds", "lely"): "import-error",
            ("latin1.eds", "editor"): "different",
        }
        for name, fixture in report["fixtures"].items():
            rows = fixture["observations"]
            self.assertEqual(set(rows), {"python", "lely", "editor", "cankit"})
            for tool, row in rows.items():
                with self.subTest(case=name, parser=tool):
                    self.assertEqual(row["status"], expected.get((name, tool), "match"))
        rows = report["fixtures"]["latin1.eds"]["observations"]
        self.assertEqual(rows["editor"]["raw"]["name"], "\ufffdldruck")
        for tool in ("python", "lely"):
            self.assertIn("decode", rows[tool]["detail"])
            self.assertIn("section headers", report["fixtures"]["bom.eds"]["observations"][tool]["detail"])
