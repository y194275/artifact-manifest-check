import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import artifact_mcp as am
import manifest_check as mc


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "workspace"
        self.root.mkdir()
        self.source = self.root / "original"
        self.target = self.root / "copy"
        self.source.mkdir()
        self.target.mkdir()
        (self.source / "same.txt").write_bytes(b"same")
        (self.source / "old.txt").write_bytes(b"old")
        (self.target / "same.txt").write_bytes(b"same")
        (self.target / "new.txt").write_bytes(b"new")
        self.w = am.Workspace(self.root)

    def test_snapshot_is_read_only_and_compatible(self):
        before = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*"))
        manifest = self.w.snapshot("original")
        self.assertEqual(mc.verify_manifest(self.source, manifest), 2)
        self.assertEqual(before, sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*")))

    def test_compare_reports_changes(self):
        (self.target / "same.txt").write_bytes(b"changed")
        r = self.w.compare("original", "copy")
        self.assertFalse(r["ok"])
        self.assertEqual(r["summary"], dict(unchanged=0, changed=1, missing=1, added=1, error=0))

    def test_check_saved_baseline(self):
        p = self.root / "trusted.json"
        p.write_text(json.dumps(self.w.snapshot("original")), encoding="utf8")
        before = p.read_bytes()
        self.assertTrue(self.w.check("original", "trusted.json")["ok"])
        self.assertFalse(self.w.check("copy", "trusted.json")["ok"])
        self.assertEqual(p.read_bytes(), before)

    def test_v1_strict(self):
        p = self.root / "trusted.json"
        p.write_text(json.dumps(mc.create_manifest(self.target, ["same.txt"])), encoding="utf8")
        self.assertTrue(self.w.check("copy", "trusted.json")["ok"])
        self.assertEqual(self.w.check("copy", "trusted.json", True)["summary"]["added"], 1)

    def test_traversal_absolute_and_invalid_paths(self):
        for path in ["../", "../outside", "/etc", "C:/Users", "a\\b", "NUL", "a/../copy", ""]:
            with self.subTest(path=path), self.assertRaises(am.ScopeError):
                self.w.snapshot(path)
        with self.assertRaises(am.ScopeError):
            self.w.check("copy", "../baseline.json")

    def test_root_required_and_not_home_or_disk(self):
        for p in [Path("."), Path.home(), Path(self.root.anchor)]:
            with self.subTest(root=str(p)), self.assertRaises(am.ScopeError):
                am.Workspace(p)

    def test_overlapping_folders_rejected(self):
        for a, b in [("original", "original"), (".", "copy"), ("original", ".")]:
            with self.assertRaisesRegex(am.ScopeError, "non-overlapping"):
                self.w.compare(a, b)

    def test_manifest_inside_folder_rejected(self):
        (self.source / "trusted.json").write_text("{}", encoding="utf8")
        with self.assertRaisesRegex(am.ScopeError, "outside"):
            self.w.check("original", "original/trusted.json")

    def test_duplicate_json_keys_rejected(self):
        (self.root / "trusted.json").write_text('{"schema":1,"schema":2}', encoding="utf8")
        with self.assertRaises(am.ScopeError):
            self.w.check("copy", "trusted.json")

    def test_file_budget_before_hash(self):
        with mock.patch.object(am, "MAX_SCOPE_FILES", 1), mock.patch.object(mc, "fingerprint") as fp:
            with self.assertRaisesRegex(am.ScopeError, "folder limit"):
                self.w.snapshot("original")
            fp.assert_not_called()

    def test_byte_budget_before_hash(self):
        with mock.patch.object(am, "MAX_SCOPE_BYTES", 1), mock.patch.object(mc, "fingerprint") as fp:
            with self.assertRaisesRegex(am.ScopeError, "folder limit"):
                self.w.compare("original", "copy")
            fp.assert_not_called()

    def test_manifest_budget(self):
        (self.root / "trusted.json").write_bytes(b"x" * 100)
        with mock.patch.object(am, "MAX_SCOPE_MANIFEST", 10), mock.patch.object(mc, "load_manifest") as load:
            with self.assertRaisesRegex(am.ScopeError, "manifest limit"):
                self.w.check("copy", "trusted.json")
            load.assert_not_called()

    def test_link_directory_and_link_manifest_rejected(self):
        outside = self.root.parent / "outside"
        outside.mkdir()
        (outside / "secret.txt").write_bytes(b"synthetic")
        link = self.root / "link"
        try:
            link.symlink_to(outside, target_is_directory=True)
            (self.root / "linked.json").symlink_to(outside / "secret.txt")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable")
        with self.assertRaises(am.ScopeError):
            self.w.snapshot("link")
        with self.assertRaises(am.ScopeError):
            self.w.check("copy", "linked.json")


if __name__ == "__main__":
    unittest.main()
