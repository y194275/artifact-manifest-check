"""Regression tests for portable, version-independent Unicode path comparison."""
from __future__ import annotations

from contextlib import nullcontext
import hashlib
import json
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import manifest_check as core
from unicode_casefold import CASE_FOLD, SOURCE_SHA256, TABLE_SHA256, UNICODE_VERSION, casefold


class UnicodePathTests(unittest.TestCase):
    def manifest(self, paths):
        return {"schema": core.SCHEMA,
                "files": [{"path": name, "size": 0, "sha256": "a" * 64} for name in paths]}

    def test_table_is_pinned_and_immutable(self):
        self.assertEqual(UNICODE_VERSION, "16.0.0")
        self.assertEqual(SOURCE_SHA256, "6f1f9c588eb4a5c718d9e8f93b782685e5c7fec872cf05e8e6878053599e09bb")
        self.assertEqual(TABLE_SHA256, "2ec4e9893711379017c5d0365e3f703852b06ad6e6afae45009ee40a9c19f7ba")
        self.assertEqual(len(CASE_FOLD), 1557)
        raw = json.dumps(dict(CASE_FOLD), ensure_ascii=False, separators=(",", ":")).encode("utf8")
        self.assertEqual(hashlib.sha256(raw).hexdigest(), TABLE_SHA256)
        with self.assertRaises(TypeError):
            CASE_FOLD["A"] = "changed"

    def test_full_folding_vectors_without_normalization(self):
        vectors = {
            "Straße STRAẞE": "strasse strasse",
            "I ı İ": "i ı i\u0307",
            "é e\u0301": "é e\u0301",
            "Σ σ ς": "σ σ σ",
            "ﬃ": "ffi",
            "Ꭰ ꭰ": "Ꭰ Ꭰ",
            "\U00010400": "\U00010428",
            "\u1c89": "\u1c8a",
            "\U00010d50": "\U00010d70",
            "写真😀/report.txt": "写真😀/report.txt",
        }
        for value, expected in vectors.items():
            with self.subTest(value=ascii(value)):
                self.assertEqual(casefold(value), expected)
                self.assertEqual(casefold(expected), expected)

    def test_sharp_s_case_variants_are_rejected(self):
        paths = ["Straße.txt", "STRAẞE.txt"]
        with self.assertRaisesRegex(ValueError, "case-conflicting"):
            core.unique_paths(paths)
        with self.assertRaisesRegex(ValueError, "case-conflicting"):
            core.validate_entries(self.manifest(paths))

    def test_distinct_dotless_i_and_normalization_forms_are_preserved(self):
        for paths in [["I.txt", "ı.txt"], ["é.txt", "e\u0301.txt"]]:
            with self.subTest(paths=paths):
                before = list(paths)
                core.unique_paths(paths)
                scope, entries = core.validate_entries(self.manifest(paths))
                self.assertEqual(scope, "selected")
                self.assertEqual(list(entries), before)
                self.assertEqual([entry["path"] for entry in entries.values()], before)

    def test_unicode_16_variants_conflict_on_every_python_version(self):
        for paths in [["\u1c89.txt", "\u1c8a.txt"], ["\U00010d50.txt", "\U00010d70.txt"]]:
            with self.subTest(paths=paths):
                with self.assertRaisesRegex(ValueError, "case-conflicting"):
                    core.unique_paths(paths)
                with self.assertRaisesRegex(ValueError, "case-conflicting"):
                    core.validate_entries(self.manifest(paths))

    def test_directory_scan_uses_the_same_unicode_table(self):
        # Synthetic entries avoid OS normalization and case-insensitive volumes
        # preventing the fixture from being created before our validator runs.
        for names in [["Straße.txt", "STRAẞE.txt"], ["\u1c89.txt", "\u1c8a.txt"]]:
            with self.subTest(names=names), tempfile.TemporaryDirectory() as root:
                entries = [SimpleNamespace(name=name, path=str(Path(root) / name),
                                           stat=lambda **_: SimpleNamespace(st_mode=stat.S_IFREG))
                           for name in names]
                with patch.object(core.os, "scandir", return_value=nullcontext(entries)):
                    with self.assertRaisesRegex(ValueError, "case-conflicting"):
                        core.scan_files(Path(root))


if __name__ == "__main__":
    unittest.main()
