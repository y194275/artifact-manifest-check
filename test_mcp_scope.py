from contextlib import contextmanager, redirect_stderr, redirect_stdout
import io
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
        w = am.Workspace(self.root, max_files=1)
        with mock.patch.object(mc, "fingerprint") as fp:
            with self.assertRaisesRegex(am.ScopeError, "folder limit"):
                w.snapshot("original")
            fp.assert_not_called()

    def test_byte_budget_before_hash(self):
        w = am.Workspace(self.root, max_total_bytes=1)
        with mock.patch.object(mc, "fingerprint") as fp:
            with self.assertRaisesRegex(am.ScopeError, "folder limit"):
                w.compare("original", "copy")
            fp.assert_not_called()

    def test_manifest_budget(self):
        (self.root / "trusted.json").write_bytes(b"x" * 100)
        w = am.Workspace(self.root, max_manifest_bytes=10)
        with mock.patch.object(mc, "load_manifest") as load:
            with self.assertRaisesRegex(am.ScopeError, "manifest limit"):
                w.check("copy", "trusted.json")
            load.assert_not_called()

    def test_default_limits_preserved(self):
        self.assertEqual(self.w.max_files, 256)
        self.assertEqual(self.w.max_total_bytes, 1024 ** 3)
        self.assertEqual(self.w.max_manifest_bytes, 512 * 1024)

    def test_configured_limits_are_independent_and_inclusive(self):
        exact = am.Workspace(self.root, max_files=2, max_total_bytes=7)
        self.assertEqual(len(exact.snapshot("original")["files"]), 2)
        too_small = am.Workspace(self.root, max_total_bytes=6)
        with self.assertRaisesRegex(am.ScopeError, "6 total bytes"):
            too_small.snapshot("original")
        self.assertEqual(len(self.w.snapshot("original")["files"]), 2)

    def test_file_limit_can_exceed_default(self):
        for index in range(255):
            (self.source / f"extra-{index:03d}.txt").write_bytes(b"")
        with self.assertRaisesRegex(am.ScopeError, "256 files"):
            self.w.snapshot("original")
        larger = am.Workspace(self.root, max_files=257)
        self.assertEqual(len(larger.snapshot("original")["files"]), 257)

    def test_manifest_budget_boundary_and_entry_budget(self):
        manifest = self.w.snapshot("original")
        payload = json.dumps(manifest, ensure_ascii=True).encode("utf8")
        (self.root / "trusted.json").write_bytes(payload)
        exact = am.Workspace(self.root, max_manifest_bytes=len(payload))
        self.assertTrue(exact.check("original", "trusted.json")["ok"])
        too_small = am.Workspace(self.root, max_manifest_bytes=len(payload) - 1)
        with self.assertRaisesRegex(am.ScopeError, "manifest limit"):
            too_small.validate_baseline(manifest)
        with self.assertRaisesRegex(am.ScopeError, "1 files"):
            am.Workspace(self.root, max_files=1).validate_baseline(manifest)

    def test_invalid_budget_types_and_ranges(self):
        for name in ("max_files", "max_total_bytes", "max_manifest_bytes"):
            for value in (0, -1, True, 1.5, "1"):
                with self.subTest(name=name, value=value), self.assertRaises(am.ScopeError):
                    am.Workspace(self.root, **{name: value})
        for name, value in (("max_files", mc.MAX_ENTRIES + 1),
                            ("max_manifest_bytes", mc.MAX_MANIFEST_BYTES + 1)):
            with self.subTest(name=name), self.assertRaises(am.ScopeError):
                am.Workspace(self.root, **{name: value})
        maximum = am.Workspace(self.root, max_files=mc.MAX_ENTRIES,
                               max_manifest_bytes=mc.MAX_MANIFEST_BYTES)
        self.assertEqual(maximum.max_files, mc.MAX_ENTRIES)
        self.assertEqual(maximum.max_manifest_bytes, mc.MAX_MANIFEST_BYTES)

    @contextmanager
    def available_sdk(self):
        with (mock.patch.object(am.sys, "version_info", (3, 11, 0)),
              mock.patch.object(am, "_sdk_components"),
              mock.patch.object(am, "create_server") as create,
              mock.patch.object(am.metadata, "version", return_value=am.SDK_VERSION)):
            yield create

    def test_check_reports_configuration_without_starting_server(self):
        before = sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*"))
        output, errors = io.StringIO(), io.StringIO()
        with self.available_sdk() as create, redirect_stdout(output), redirect_stderr(errors):
            code = am.main(["--root", str(self.root), "--check", "--max-files", "300",
                            "--max-total-mib", "2048", "--max-manifest-kib", "1024"])
        report = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(report["schema"], "artifact-mcp-check-v1")
        self.assertTrue(report["ok"])
        self.assertEqual(report["root"], str(self.root))
        self.assertEqual(report["limits"], {"max_files": 300,
                         "max_total_bytes": 2048 * 1024 ** 2,
                         "max_manifest_bytes": 1024 * 1024})
        self.assertEqual(report["sdk"], {"available": True,
                         "expected_version": am.SDK_VERSION, "installed_version": am.SDK_VERSION})
        create.return_value.run.assert_not_called()
        self.assertEqual(errors.getvalue(), "")
        self.assertEqual(before, sorted(p.relative_to(self.root).as_posix() for p in self.root.rglob("*")))

    def test_check_missing_sdk_is_actionable_json(self):
        output = io.StringIO()
        with (mock.patch.object(am.sys, "version_info", (3, 11, 0)),
              mock.patch.object(am, "_sdk_components", side_effect=ImportError),
              mock.patch.object(am.metadata, "version", side_effect=am.metadata.PackageNotFoundError),
              redirect_stdout(output)):
            code = am.main(["--root", str(self.root), "--check"])
        report = json.loads(output.getvalue())
        self.assertEqual(code, 1)
        self.assertFalse(report["ok"])
        self.assertFalse(report["sdk"]["available"])
        self.assertIsNone(report["sdk"]["installed_version"])
        self.assertIn("optional MCP extra", report["errors"][0])

    def test_check_invalid_root_reports_error_and_does_not_start(self):
        output = io.StringIO()
        with self.available_sdk() as create, redirect_stdout(output):
            code = am.main(["--root", str(self.root / "missing"), "--check"])
        report = json.loads(output.getvalue())
        self.assertEqual(code, 1)
        self.assertFalse(report["ok"])
        self.assertTrue(report["sdk"]["available"])
        self.assertIn("workspace is not available", report["errors"][0])
        create.assert_not_called()

    def test_check_rejects_unlistable_root(self):
        with self.available_sdk(), mock.patch.object(am.os, "scandir", side_effect=PermissionError):
            report = am.check_setup(self.root)
        self.assertFalse(report["ok"])
        self.assertIn("cannot be listed", report["errors"][0])

    def test_check_python_requirement_without_importing_sdk(self):
        with (self.available_sdk(), mock.patch.object(am.sys, "version_info", (3, 10, 0)),
              mock.patch.object(am, "_sdk_components") as components):
            report = am.check_setup(self.root)
        self.assertFalse(report["ok"])
        self.assertFalse(report["sdk"]["available"])
        self.assertIn("Python 3.11", report["errors"][0])
        components.assert_not_called()

    def test_check_sdk_initialization_failure_has_bounded_diagnostic(self):
        with self.available_sdk() as create:
            create.side_effect = RuntimeError("private details")
            report = am.check_setup(self.root)
        self.assertFalse(report["ok"])
        self.assertFalse(report["sdk"]["available"])
        self.assertEqual(report["errors"], ["MCP SDK initialization failed (RuntimeError)."])

    def test_normal_start_keeps_stdout_clean_and_uses_limits(self):
        output, errors = io.StringIO(), io.StringIO()
        with self.available_sdk() as create, redirect_stdout(output), redirect_stderr(errors):
            code = am.main(["--root", str(self.root), "--max-files", "300",
                            "--max-total-mib", "2", "--max-manifest-kib", "64"])
        self.assertEqual(code, 0)
        self.assertEqual(output.getvalue(), "")
        self.assertEqual(errors.getvalue(), "")
        workspace = create.call_args.args[0]
        self.assertEqual((workspace.max_files, workspace.max_total_bytes, workspace.max_manifest_bytes),
                         (300, 2 * 1024 ** 2, 64 * 1024))
        create.return_value.run.assert_called_once_with(transport="stdio")

    def test_normal_missing_sdk_keeps_error_off_stdout(self):
        output, errors = io.StringIO(), io.StringIO()
        with (mock.patch.object(am.sys, "version_info", (3, 11, 0)),
              mock.patch.object(am, "create_server", side_effect=ImportError),
              redirect_stdout(output), redirect_stderr(errors)):
            code = am.main(["--root", str(self.root)])
        self.assertEqual(code, 1)
        self.assertEqual(output.getvalue(), "")
        self.assertIn("optional MCP extra", errors.getvalue())

    def test_cli_invalid_budget_arguments_fail_before_sdk(self):
        for flag, value in (("--max-files", "0"), ("--max-files", str(mc.MAX_ENTRIES + 1)),
                            ("--max-total-mib", "-1"), ("--max-total-mib", "1.5"),
                            ("--max-manifest-kib", "0"),
                            ("--max-manifest-kib", str(mc.MAX_MANIFEST_BYTES // 1024 + 1))):
            with (self.subTest(flag=flag, value=value), redirect_stderr(io.StringIO()),
                  mock.patch.object(am, "create_server") as create,
                  self.assertRaises(SystemExit) as raised):
                am.main(["--root", str(self.root), "--check", flag, value])
            self.assertEqual(raised.exception.code, 2)
            create.assert_not_called()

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
