"""Offline artifact manifest generation and verification, Python 3.10+."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

from unicode_casefold import casefold

SCHEMA = "artifact-manifest-v1"
DIRECTORY_SCHEMA = "artifact-manifest-v2"
REPORT_SCHEMA = "artifact-check-report-v1"
VERSION = "0.3.0"
MAX_JOBS = 16
MAX_SCAN_NODES = 50000
MAX_SCAN_DEPTH = 64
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
        key = casefold(path)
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
    if isinstance(manifest, dict) and manifest.get("schema") == DIRECTORY_SCHEMA:
        report = check_manifest(root, manifest, jobs=1)
        if not report["ok"]:
            raise ValueError("directory integrity mismatch; run check for details")
        return report["summary"]["unchanged"]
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


def valid_jobs(jobs: int) -> int:
    if type(jobs) is not int or not 1 <= jobs <= MAX_JOBS:
        raise ValueError("jobs must be between 1 and 16")
    return jobs


def job_arg(text: str) -> int:
    try:
        return valid_jobs(int(text))
    except ValueError as exc:
        raise argparse.ArgumentTypeError("jobs must be between 1 and 16") from exc


def scan_files(root: Path) -> list[str]:
    """Enumerate regular files without following links. Include hidden files.

    Empty directories are intentionally not tracked. The root must be trusted
    and stable; this is not a race-resistant sandbox.
    """
    root = root_path(root)
    stack = [(root, "", 0)]
    files: list[str] = []
    seen = set()
    nodes = 0
    while stack:
        directory, prefix, depth = stack.pop()
        if depth > MAX_SCAN_DEPTH:
            raise ValueError("directory depth limit exceeded")
        with os.scandir(directory) as listing:
            for item in listing:
                nodes += 1
                if nodes > MAX_SCAN_NODES:
                    raise ValueError("directory entry limit exceeded")
                name = f"{prefix}/{item.name}" if prefix else item.name
                components(name)
                key = casefold(name)
                if key in seen:
                    raise ValueError("duplicate or case-conflicting path")
                seen.add(key)
                st = item.stat(follow_symlinks=False)
                if stat.S_ISLNK(st.st_mode) or (
                    getattr(st, "st_file_attributes", 0)
                    & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
                ):
                    raise ValueError("directory contains a link or reparse point")
                if stat.S_ISDIR(st.st_mode):
                    stack.append((Path(item.path), name, depth + 1))
                elif stat.S_ISREG(st.st_mode):
                    files.append(name)
                    if len(files) > MAX_ENTRIES:
                        raise ValueError("manifest entry count out of range")
                else:
                    raise ValueError("directory contains a non-regular file")
    return sorted(files)


def map_files(function, paths, jobs: int) -> list:
    valid_jobs(jobs)
    if jobs == 1 or len(paths) < 2:
        return [function(path) for path in paths]
    with ThreadPoolExecutor(max_workers=min(jobs, len(paths))) as pool:
        # executor.map preserves order. Every task reads one selected file.
        return list(pool.map(function, paths))


def snapshot_manifest(root: Path, jobs: int = 4) -> dict:
    root = root_path(root)
    valid_jobs(jobs)
    paths = scan_files(root)
    entries = map_files(lambda path: fingerprint(root, path), paths, jobs)
    if scan_files(root) != paths:
        raise ValueError("directory changed during snapshot")
    return {"schema": DIRECTORY_SCHEMA, "scope": "directory", "files": entries}


def validate_entries(manifest: dict) -> tuple[str, dict]:
    if not isinstance(manifest, dict):
        raise ValueError("invalid manifest schema")
    schema = manifest.get("schema")
    if schema == SCHEMA and set(manifest) == {"schema", "files"}:
        scope = "selected"
    elif (schema == DIRECTORY_SCHEMA and set(manifest) == {"schema", "scope", "files"}
          and manifest["scope"] == "directory"):
        scope = "directory"
    else:
        raise ValueError("invalid manifest schema")
    entries = manifest["files"]
    if not isinstance(entries, list) or len(entries) > MAX_ENTRIES:
        raise ValueError("manifest entry count out of range")
    if scope == "selected" and not entries:
        raise ValueError("manifest entry count out of range")
    result = {}
    seen = set()
    for entry in entries:
        if (not isinstance(entry, dict) or set(entry) != {"path", "size", "sha256"}
                or type(entry["size"]) is not int or entry["size"] < 0
                or not isinstance(entry["sha256"], str)
                or not HEX.fullmatch(entry["sha256"])):
            raise ValueError("invalid manifest entry")
        name = entry["path"]
        components(name)
        key = casefold(name)
        if key in seen:
            raise ValueError("duplicate or case-conflicting path")
        seen.add(key)
        result[name] = entry
    return scope, result


def check_manifest(root: Path, manifest: dict, *, strict: bool = False,
                   jobs: int = 4) -> dict:
    """Check every listed file, with optional detection of unlisted files.

    Validate all manifest paths before doing any filesystem work. In directory
    scope an unsafe or incomplete enumeration is a hard error, not a partial
    success. Errors for individual listed files have stable categories.
    """
    valid_jobs(jobs)
    scope, expected = validate_entries(manifest)
    root = root_path(root)
    check_extra = strict or scope == "directory"
    actual = set(scan_files(root)) if check_extra else None

    def inspect(name: str) -> dict:
        if actual is not None and name not in actual:
            return {"path": name, "status": "missing"}
        try:
            observed = fingerprint(root, name)
        except (FileNotFoundError, NotADirectoryError):
            return {"path": name, "status": "missing"}
        except (OSError, ValueError, RuntimeError) as exc:
            return {"path": name, "status": "error", "reason": type(exc).__name__}
        if observed == expected[name]:
            return {"path": name, "status": "unchanged"}
        return {"path": name, "status": "changed",
                "expected_size": expected[name]["size"], "actual_size": observed["size"],
                "expected_sha256": expected[name]["sha256"],
                "actual_sha256": observed["sha256"]}

    records = map_files(inspect, sorted(expected), jobs)
    if actual is not None:
        records.extend({"path": name, "status": "added"} for name in sorted(actual - set(expected)))
        if set(scan_files(root)) != actual:
            raise ValueError("directory changed during check")
    records.sort(key=lambda entry: entry["path"])
    summary = {key: 0 for key in ("unchanged", "changed", "missing", "added", "error")}
    for record in records:
        summary[record["status"]] += 1
    ok = not any(summary[k] for k in ("changed", "missing", "added", "error"))
    return {"schema": REPORT_SCHEMA, "ok": ok, "scope": scope,
            "extra_files_checked": check_extra, "summary": summary, "files": records}


def snapshot_to_file(root: Path, output: Path, jobs: int = 4) -> int:
    root = root_path(root)
    if output.resolve().is_relative_to(root):
        raise ValueError("snapshot manifest must be saved outside the checked folder")
    if output.exists() or output.is_symlink():
        raise FileExistsError("snapshot output already exists")
    manifest = snapshot_manifest(root, jobs)
    payload = json.dumps(manifest, ensure_ascii=True, indent=2, sort_keys=True) + "\n"
    if len(payload.encode("utf8")) > MAX_MANIFEST_BYTES:
        raise ValueError("generated manifest too large")
    # Never overwrite, even if another process creates the target in between.
    with output.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(payload)
    return len(manifest["files"])


def report_text(report: dict, *, verbose: bool = False) -> str:
    # Escape control characters and non-ASCII for safe output on legacy shells.
    lines = ["OK: all checked files match" if report["ok"] else "DIFFERENCES OR ERRORS FOUND"]
    for item in report["files"]:
        if verbose or item["status"] != "unchanged":
            lines.append(f'{item["status"].upper():9} {json.dumps(item["path"], ensure_ascii=True)}')
    lines.append(" | ".join(f"{key}: {value}" for key, value in report["summary"].items()))
    if not report["extra_files_checked"]:
        lines.append("Unlisted files were not checked (use --strict to include them).")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    subs = parser.add_subparsers(dest="action", required=True)
    create = subs.add_parser("create", help="hash explicitly selected files")
    create.add_argument("--root", type=Path, required=True)
    create.add_argument("--output", type=Path, help="new UTF-8 JSON file; never overwrite")
    create.add_argument("paths", nargs="+")
    verify = subs.add_parser("verify", help="verify listed files")
    verify.add_argument("--root", type=Path, required=True)
    verify.add_argument("manifest", type=Path)
    snapshot = subs.add_parser("snapshot", help="record all regular files in a folder")
    snapshot.add_argument("--root", type=Path, required=True)
    snapshot.add_argument("--output", type=Path, required=True, help="new manifest outside the folder")
    snapshot.add_argument("--jobs", type=job_arg, default=4)
    check = subs.add_parser("check", help="report changed, missing, added and unreadable files")
    check.add_argument("--root", type=Path, required=True)
    check.add_argument("manifest", type=Path)
    check.add_argument("--strict", action="store_true", help="also check unlisted files for v1 manifests")
    check.add_argument("--json", action="store_true", help="write a structured report")
    check.add_argument("--verbose", action="store_true", help="include unchanged files in text reports")
    check.add_argument("--jobs", type=job_arg, default=4)
    subs.add_parser("gui", help="open the optional desktop interface")
    args = parser.parse_args(argv)
    try:
        if args.action == "gui":
            from artifact_gui import main as gui_main
            return gui_main()
        if args.action == "snapshot":
            count = snapshot_to_file(args.root, args.output, args.jobs)
            print(f"OK: {count} file(s) recorded")
            return 0
        if args.action == "check":
            report = check_manifest(args.root, load_manifest(args.manifest),
                                    strict=args.strict, jobs=args.jobs)
            print(json.dumps(report, ensure_ascii=True, sort_keys=True)
                  if args.json else report_text(report, verbose=args.verbose))
            return 0 if report["ok"] else 1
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
        if args.action == "check" and args.json:
            print(json.dumps({"schema": REPORT_SCHEMA, "ok": False,
                              "error": {"kind": type(exc).__name__,
                                        "message": "Invalid input or incomplete check"}},
                             ensure_ascii=True, sort_keys=True))
        else:
            print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
