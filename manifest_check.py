"""Offline artifact manifest generation and verification, Python 3.10+."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

SCHEMA = "artifact-manifest-v1"
HEX = re.compile(r"[0-9a-f]{64}\Z")
RESERVED = {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"} | {
    f"{p}{n}" for p in ("COM", "LPT") for n in range(1, 10)
} | {f"{p}{n}" for p in ("COM", "LPT") for n in ("¹", "²", "³")
}
MAX_MANIFEST_BYTES = 4 * 1024 * 1024
MAX_ENTRIES = 10000


def components(value: str) -> list[str]:
    if not isinstance(value, str) or not value:
        raise ValueError("path must be a nonempty string")
    parts = value.split("/")
    for part in parts:
        if (not part or part in (".", "..") or part.endswith((".", " "))
                or any(ord(c) < 32 or c in '\\:*?"<>|' for c in part)
                or part.split(".")[0].upper() in RESERVED):
            raise ValueError("unsafe or nonportable relative path")
    return parts


def root_path(root: Path) -> Path:
    result = root.resolve(strict=True)
    if not result.is_dir():
        raise ValueError("root must be a directory")
    return result


def checked_file(root: Path, relative: str) -> Path:
    parts = components(relative)
    p = root
    for part in parts:
        p = p / part
        info = p.lstat()
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
        ):
            raise ValueError("links and reparse points are not supported")
    resolved = p.resolve(strict=True)
    if not resolved.is_relative_to(root) or not stat.S_ISREG(p.lstat().st_mode):
        raise ValueError("expected a regular file within root")
    return resolved


def fingerprint(root: Path, relative: str) -> dict:
    file = checked_file(root, relative)
    h = hashlib.sha256()
    size = 0
    with file.open("rb") as stream:
        before = os.fstat(stream.fileno())
        if not stat.S_ISREG(before.st_mode):
            raise ValueError("expected a regular file")
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
            size += len(block)
        after = os.fstat(stream.fileno())
    if (size != before.st_size or before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns):
        raise ValueError("file changed while hashing")
    return {"path": relative, "size": size, "sha256": h.hexdigest()}


def unique_paths(paths: list[str]) -> None:
    if not 1 <= len(paths) <= MAX_ENTRIES:
        raise ValueError("manifest entry count out of range")
    seen = set()
    for path in paths:
        components(path)
        key = path.casefold()
        if key in seen:
            raise ValueError("duplicate or case-conflicting path")
        seen.add(key)


def create_manifest(root: Path, paths: list[str]) -> dict:
    root = root_path(root)
    unique_paths(paths)
    return {"schema": SCHEMA, "files": [fingerprint(root, p) for p in sorted(paths)]}


def no_duplicate_keys(pairs: list[tuple]) -> dict:
    result = {}
    for key, val in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = val
    return result


def load_manifest(path: Path) -> dict:
    if not path.is_file():
        raise ValueError("manifest must be a regular file")
    with path.open("rb") as stream:
        raw = stream.read(MAX_MANIFEST_BYTES + 1)
    if len(raw) > MAX_MANIFEST_BYTES:
        raise ValueError("manifest too large")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=no_duplicate_keys)


def verify_manifest(root: Path, manifest: dict) -> int:
    root = root_path(root)
    if (not isinstance(manifest, dict) or set(manifest) != {"schema", "files"}
            or manifest["schema"] != SCHEMA or not isinstance(manifest["files"], list)):
        raise ValueError("invalid manifest schema")
    entries = manifest["files"]
    paths = []
    for entry in entries:
        if (not isinstance(entry, dict) or set(entry) != {"path", "size", "sha256"}
                or type(entry["size"]) is not int or entry["size"] < 0
                or not isinstance(entry["sha256"], str)
                or not HEX.fullmatch(entry["sha256"])):
            raise ValueError("invalid manifest entry")
        paths.append(entry["path"])
    unique_paths(paths)
    for entry in entries:
        if fingerprint(root, entry["path"]) != entry:
            raise ValueError("artifact integrity mismatch")
    return len(entries)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    create = subs.add_parser("create", help="hash explicitly selected files")
    create.add_argument("--root", type=Path, required=True)
    create.add_argument("--output", type=Path, help="new UTF-8 JSON file; never overwrite")
    create.add_argument("paths", nargs="+")
    verify = subs.add_parser("verify", help="verify listed files")
    verify.add_argument("--root", type=Path, required=True)
    verify.add_argument("manifest", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "create":
            payload = json.dumps(create_manifest(args.root, args.paths),
                                 ensure_ascii=True, indent=2, sort_keys=True) + "\n"
            if len(payload.encode("utf-8")) > MAX_MANIFEST_BYTES:
                raise ValueError("generated manifest too large")
            if args.output is None:
                sys.stdout.write(payload)
            else:
                with args.output.open("x", encoding="utf-8", newline="\n") as stream:
                    stream.write(payload)
        else:
            count = verify_manifest(args.root, load_manifest(args.manifest))
            print(f"OK: {count} file(s) verified")
        return 0
    except (OSError, ValueError, RuntimeError, RecursionError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())