import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import manifest_check as mc
from artifact_gui import localized_report


class DirectoryWorkflowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "folder"
        self.root.mkdir()
        (self.root / "sub").mkdir()
        (self.root / "a.txt").write_bytes(b"abc")
        (self.root / "sub" / "b.txt").write_bytes(b"def")
        self.output = self.base / "snapshot.json"

    def snapshot(self):
        return mc.snapshot_manifest(self.root, jobs=1)

    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = mc.main(list(args))
        return rc, out.getvalue(), err.getvalue()

    def test_v2_scope_and_compatibility(self):
        m = self.snapshot()
        self.assertEqual(m["schema"], mc.DIRECTORY_SCHEMA)
        self.assertEqual(m["scope"], "directory")
        self.assertEqual(mc.verify_manifest(self.root, m), 2)

    def test_aggregate_changes(self):
        m = self.snapshot()
        (self.root / "a.txt").write_bytes(b"xyz")
        (self.root / "sub" / "b.txt").unlink()
        (self.root / "new.txt").write_bytes(b"new")
        r = mc.check_manifest(self.root, m)
        self.assertFalse(r["ok"])
        self.assertEqual(r["summary"], dict(unchanged=0, changed=1, missing=1, added=1, error=0))
        self.assertEqual([(x["path"], x["status"]) for x in r["files"]],
                         [("a.txt", "changed"), ("new.txt", "added"), ("sub/b.txt", "missing")])
        with self.assertRaisesRegex(ValueError, "directory integrity mismatch"):
            mc.verify_manifest(self.root, m)

    def test_v1_selected_versus_strict(self):
        m = mc.create_manifest(self.root, ["a.txt"])
        self.assertTrue(mc.check_manifest(self.root, m)["ok"])
        self.assertFalse(mc.check_manifest(self.root, m)["extra_files_checked"])
        self.assertEqual(mc.check_manifest(self.root, m, strict=True)["summary"]["added"], 1)

    def test_all_entries_validated_before_read(self):
        m = self.snapshot()
        m["files"][1]["path"] = "../outside"
        with mock.patch.object(mc, "fingerprint") as fp, self.assertRaises(ValueError):
            mc.check_manifest(self.root, m)
        fp.assert_not_called()

    def test_parallel_determinism(self):
        self.assertEqual(self.snapshot(), mc.snapshot_manifest(self.root, jobs=8))
        self.assertEqual(mc.check_manifest(self.root, self.snapshot(), jobs=1),
                         mc.check_manifest(self.root, self.snapshot(), jobs=8))

    def test_hidden_and_unicode_files(self):
        (self.root / ".hidden").write_bytes(b"hi")
        (self.root / "日本語.txt").write_bytes(b"ja")
        self.assertEqual([x["path"] for x in self.snapshot()["files"]],
                         [".hidden", "a.txt", "sub/b.txt", "日本語.txt"])

    def test_empty_directory(self):
        (self.root / "a.txt").unlink()
        (self.root / "sub" / "b.txt").unlink()
        m = self.snapshot()
        self.assertEqual(m["files"], [])
        self.assertTrue(mc.check_manifest(self.root, m)["ok"])

    def test_snapshot_output_outside(self):
        with self.assertRaisesRegex(ValueError, "outside"):
            mc.snapshot_to_file(self.root, self.root / "manifest.json")
        self.assertFalse((self.root / "manifest.json").exists())
        self.assertEqual(mc.snapshot_to_file(self.root, self.output), 2)

    def test_snapshot_no_overwrite(self):
        self.output.write_bytes(b"keep")
        with self.assertRaises(FileExistsError):
            mc.snapshot_to_file(self.root, self.output)
        self.assertEqual(self.output.read_bytes(), b"keep")

    def test_bad_jobs(self):
        for value in [0, 17, True, "4"]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                mc.snapshot_manifest(self.root, value)

    def test_link_folder_rejected(self):
        link = self.root / "link"
        try:
            link.symlink_to(self.root / "sub", target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable on this host")
        with self.assertRaisesRegex(ValueError, "link or reparse"):
            self.snapshot()

    def test_directory_count_limit(self):
        with mock.patch.object(mc, "MAX_ENTRIES", 1), self.assertRaises(ValueError):
            self.snapshot()

    def test_directory_depth_limit(self):
        with mock.patch.object(mc, "MAX_SCAN_DEPTH", 0), self.assertRaisesRegex(ValueError, "depth"):
            self.snapshot()

    def test_scan_node_limit(self):
        with mock.patch.object(mc, "MAX_SCAN_NODES", 1), self.assertRaisesRegex(ValueError, "entry limit"):
            self.snapshot()

    def test_case_conflicting_manifest(self):
        m = self.snapshot()
        m["files"].append({**m["files"][0], "path": "A.TXT"})
        with self.assertRaisesRegex(ValueError, "case-conflicting"):
            mc.check_manifest(self.root, m)

    def test_per_file_error_does_not_hide_other_files(self):
        m = mc.create_manifest(self.root, ["a.txt", "sub/b.txt"])
        original = mc.fingerprint
        def fake(root, name):
            if name == "a.txt":
                raise PermissionError("synthetic read error")
            return original(root, name)
        with mock.patch.object(mc, "fingerprint", side_effect=fake):
            r = mc.check_manifest(self.root, m, jobs=1)
        self.assertEqual(r["summary"]["error"], 1)
        self.assertEqual(r["summary"]["unchanged"], 1)
        self.assertFalse(r["ok"])

    def test_directory_change_during_scan(self):
        with mock.patch.object(mc, "scan_files", side_effect=[["a.txt"], ["a.txt", "later"]]):
            with self.assertRaisesRegex(ValueError, "changed during snapshot"):
                self.snapshot()

    def test_cli_snapshot_and_check_json(self):
        rc, _, _ = self.cli("snapshot", "--root", str(self.root), "--output", str(self.output))
        self.assertEqual(rc, 0)
        rc, out, _ = self.cli("check", "--root", str(self.root), str(self.output), "--json")
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(out)["ok"])
        (self.root / "a.txt").unlink()
        rc, out, _ = self.cli("check", "--root", str(self.root), str(self.output), "--json")
        self.assertEqual(rc, 1)
        self.assertEqual(json.loads(out)["summary"]["missing"], 1)

    def test_cli_error_still_json(self):
        self.output.write_text("invalid json", encoding="utf8")
        rc, out, _ = self.cli("check", "--root", str(self.root), str(self.output), "--json")
        self.assertEqual(rc, 1)
        self.assertFalse(json.loads(out)["ok"])
        self.assertIn("error", json.loads(out))

    def test_gui_report_localization(self):
        m = self.snapshot()
        (self.root / "a.txt").unlink()
        r = mc.check_manifest(self.root, m)
        self.assertIn('欠損: "a.txt"', localized_report(r, "ja"))
        self.assertIn('Missing: "a.txt"', localized_report(r, "en"))


if __name__ == "__main__":
    unittest.main()
