import contextlib
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from manifest_check import (
    create_manifest, verify_manifest, load_manifest, main, components,
    MAX_MANIFEST_BYTES,
)


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "nested").mkdir()
        (self.root / "a.txt").write_bytes(b"hello")
        (self.root / "nested" / "empty.txt").write_bytes(b"")

    def manifest(self):
        return create_manifest(self.root, ["a.txt", "nested/empty.txt"])

    def test_round_trip(self):
        m = self.manifest()
        self.assertEqual(verify_manifest(self.root, m), 2)
        self.assertEqual(m["files"][0]["sha256"], hashlib.sha256(b"hello").hexdigest())

    def test_deterministic(self):
        self.assertEqual(self.manifest(), create_manifest(self.root, ["nested/empty.txt", "a.txt"]))

    def test_mutation(self):
        m = self.manifest()
        (self.root / "a.txt").write_bytes(b"world")
        with self.assertRaisesRegex(ValueError, "integrity mismatch"):
            verify_manifest(self.root, m)

    def test_missing(self):
        m = self.manifest()
        (self.root / "a.txt").unlink()
        with self.assertRaises(FileNotFoundError):
            verify_manifest(self.root, m)

    def test_unsafe_paths(self):
        for p in ("../outside", "/outside", "C:/x", "C:\\x", "nested//x",
                  "a/./b", "a/../b", "NUL", "COM1.txt", "a:stream", "x.", "x ",
                  "a\nb", "\\\\server\\x", "LPT².txt", "COM³", ""):
            with self.subTest(path=p), self.assertRaises(ValueError):
                components(p)

    def test_duplicate_paths(self):
        for paths in (["a.txt", "a.txt"], ["a.txt", "A.TXT"]):
            with self.assertRaisesRegex(ValueError, "duplicate"):
                create_manifest(self.root, paths)

    def test_directory_rejected(self):
        with self.assertRaises(ValueError):
            create_manifest(self.root, ["nested"])

    def test_empty_manifest(self):
        with self.assertRaises(ValueError):
            create_manifest(self.root, [])

    def test_bad_schema(self):
        with self.assertRaises(ValueError):
            verify_manifest(self.root, {"schema": "other", "files": []})

    def test_bad_entry_types(self):
        for key, value in (("size", True), ("size", -1), ("sha256", "not-a-hash"),
                           ("path", None)):
            with self.subTest(key=key):
                m = self.manifest()
                m["files"][0][key] = value
                with self.assertRaises(ValueError):
                    verify_manifest(self.root, m)

    def test_unexpected_key(self):
        m = self.manifest()
        m["files"][0]["extra"] = True
        with self.assertRaises(ValueError):
            verify_manifest(self.root, m)

    def test_duplicate_json_keys(self):
        p = self.root / "manifest.json"
        p.write_text('{"schema":"a","schema":"b"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "duplicate JSON key"):
            load_manifest(p)

    def test_large_manifest(self):
        p = self.root / "large.json"
        p.write_bytes(b" " * (MAX_MANIFEST_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "too large"):
            load_manifest(p)

    def test_link_rejected(self):
        link = self.root / "link"
        try:
            link.symlink_to(self.root / "a.txt")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks unavailable on this host")
        with self.assertRaises(ValueError):
            create_manifest(self.root, ["link"])

    def test_cli_success(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["create", "--root", str(self.root), "a.txt"]), 0)
        p = self.root / "manifest.json"
        p.write_text(out.getvalue(), encoding="utf-8")
        with contextlib.redirect_stdout(io.StringIO()) as verified:
            self.assertEqual(main(["verify", "--root", str(self.root), str(p)]), 0)
        self.assertIn("OK: 1 file(s) verified", verified.getvalue())

    def test_cli_error(self):
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main(["create", "--root", str(self.root), "../x"]), 1)
        self.assertIn("ERROR", err.getvalue())

    def test_output_file(self):
        p = self.root / "new.json"
        self.assertEqual(main(["create", "--root", str(self.root),
                               "--output", str(p), "a.txt"]), 0)
        self.assertEqual(verify_manifest(self.root, load_manifest(p)), 1)

    def test_output_never_overwrites(self):
        p = self.root / "new.json"
        p.write_bytes(b"keep")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["create", "--root", str(self.root),
                                   "--output", str(p), "a.txt"]), 1)
        self.assertEqual(p.read_bytes(), b"keep")

    def test_invalid_input_creates_no_output(self):
        p = self.root / "new.json"
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["create", "--root", str(self.root),
                                   "--output", str(p), "../invalid"]), 1)
        self.assertFalse(p.exists())

    def test_no_implicit_file_discovery(self):
        (self.root / "unlisted.txt").write_bytes(b"not selected")
        self.assertEqual(len(self.manifest()["files"]), 2)


if __name__ == "__main__":
    unittest.main()