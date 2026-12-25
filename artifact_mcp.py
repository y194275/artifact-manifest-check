"""Optional, read-only stdio MCP adapter for an explicitly selected workspace.

The workspace must be stable and controlled by the operator. This adapter
limits ordinary path access, not hostile concurrent filesystem mutations.
No files are written, no commands are executed, and no HTTP server is started.
"""
from __future__ import annotations

import argparse
from importlib import metadata
import json
import os
from pathlib import Path
import stat
import sys
from typing import Any

import manifest_check as mc

MAX_SCOPE_FILES = 256
MAX_SCOPE_BYTES = 1024 ** 3
MAX_SCOPE_PATH = 1024
MAX_SCOPE_MANIFEST = 512 * 1024
SDK_VERSION = "2.4.1"


class ScopeError(ValueError):
    """A safe, bounded diagnostic for the caller."""


def plain_entry(path: Path, directory: bool) -> os.stat_result:
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, "st_file_attributes", 0) &
            getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
        raise ScopeError("Links and reparse points are not supported.")
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ScopeError("Expected a regular directory or file.")
    return info


def relative_parts(value: str, *, allow_root: bool = False) -> list[str]:
    if allow_root and value == ".":
        return []
    if not isinstance(value, str) or len(value) > MAX_SCOPE_PATH:
        raise ScopeError("Invalid relative path.")
    try:
        return mc.components(value)
    except ValueError:
        raise ScopeError("Use a portable relative path inside the configured workspace.") from None


class Workspace:
    """Read-only integrity operations in a dedicated operator-chosen folder."""

    def __init__(self, root: Path, *, max_files: int = MAX_SCOPE_FILES,
                 max_total_bytes: int = MAX_SCOPE_BYTES,
                 max_manifest_bytes: int = MAX_SCOPE_MANIFEST):
        for value, label, ceiling in (
            (max_files, "file", mc.MAX_ENTRIES),
            (max_total_bytes, "total byte", None),
            (max_manifest_bytes, "manifest byte", mc.MAX_MANIFEST_BYTES),
        ):
            if type(value) is not int or value < 1 or (ceiling is not None and value > ceiling):
                bound = f" between 1 and {ceiling}" if ceiling is not None else " greater than zero"
                raise ScopeError(f"The {label} limit must be an integer{bound}.")
        try:
            if not root.is_absolute():
                raise ScopeError("Specify an absolute workspace path.")
            plain_entry(root, True)
            root = mc.root_path(root)
            if root == Path(root.anchor) or root == Path.home().resolve():
                raise ScopeError("Choose a dedicated folder, not a disk root or home folder.")
        except ScopeError:
            raise
        except (OSError, ValueError, RuntimeError):
            raise ScopeError("The selected workspace is not available.") from None
        self.root = root
        self.max_files = max_files
        self.max_total_bytes = max_total_bytes
        self.max_manifest_bytes = max_manifest_bytes

    def resolve(self, value: str, *, directory: bool) -> Path:
        parts = relative_parts(value, allow_root=directory)
        p = self.root
        try:
            plain_entry(p, True)
            if p.resolve(strict=True) != self.root:
                raise ScopeError("Workspace location changed.")
            for i, component in enumerate(parts):
                p = p / component
                plain_entry(p, directory or i < len(parts) - 1)
            result = p.resolve(strict=True)
            if result != p or not result.is_relative_to(self.root):
                raise ScopeError("Path leaves the configured workspace.")
            return result
        except ScopeError:
            raise
        except (OSError, ValueError, RuntimeError):
            raise ScopeError("The requested relative path is not available.") from None

    def inspect(self, directory: Path) -> None:
        """Reject over-budget or unsafe folders before hashing file bytes.

        These limits describe a stable filesystem; they are not a sandbox or
        a guarantee against races or resource use by another process.
        """
        paths = mc.scan_files(directory)
        if len(paths) > self.max_files:
            raise ScopeError(f"MCP folder limit exceeded: {self.max_files} files.")
        total = 0
        for name in paths:
            relative_parts(name)
            p = mc.checked_file(directory, name)
            size = plain_entry(p, False).st_size
            total += size
            if total > self.max_total_bytes:
                raise ScopeError(f"MCP folder limit exceeded: {self.max_total_bytes} total bytes.")

    def validate_baseline(self, manifest: dict) -> None:
        _, entries = mc.validate_entries(manifest)
        if len(entries) > self.max_files:
            raise ScopeError(f"MCP manifest limit exceeded: {self.max_files} files.")
        for name in entries:
            relative_parts(name)
        if len(json.dumps(manifest, ensure_ascii=True).encode("utf-8")) > self.max_manifest_bytes:
            raise ScopeError(f"MCP manifest limit exceeded: {self.max_manifest_bytes} bytes.")

    def snapshot(self, directory: str) -> dict:
        try:
            folder = self.resolve(directory, directory=True)
            self.inspect(folder)
            result = mc.snapshot_manifest(folder, jobs=1)
            self.validate_baseline(result)
            return result
        except ScopeError:
            raise
        except (OSError, ValueError, RuntimeError, RecursionError):
            raise ScopeError("Snapshot failed: unreadable, unsafe or changing folder.") from None

    def check(self, directory: str, manifest_path: str, strict: bool = False) -> dict:
        try:
            folder = self.resolve(directory, directory=True)
            baseline = self.resolve(manifest_path, directory=False)
            if baseline.is_relative_to(folder):
                raise ScopeError("Keep the trusted manifest outside the folder being checked.")
            if plain_entry(baseline, False).st_size > self.max_manifest_bytes:
                raise ScopeError(f"MCP manifest limit exceeded: {self.max_manifest_bytes} bytes.")
            manifest = mc.load_manifest(baseline)
            self.validate_baseline(manifest)
            self.inspect(folder)
            return mc.check_manifest(folder, manifest, strict=strict, jobs=1)
        except ScopeError:
            raise
        except (OSError, ValueError, RuntimeError, RecursionError):
            raise ScopeError("Check failed: invalid manifest or unreadable, unsafe or changing folder.") from None

    def compare(self, original: str, copy: str) -> dict:
        try:
            source = self.resolve(original, directory=True)
            target = self.resolve(copy, directory=True)
            if source.is_relative_to(target) or target.is_relative_to(source):
                raise ScopeError("Choose two distinct, non-overlapping folders.")
            self.inspect(source)
            self.inspect(target)
            manifest = mc.snapshot_manifest(source, jobs=1)
            self.validate_baseline(manifest)
            return mc.check_manifest(target, manifest, jobs=1)
        except ScopeError:
            raise
        except (OSError, ValueError, RuntimeError, RecursionError):
            raise ScopeError("Comparison failed: unreadable, unsafe or changing folder.") from None


def _sdk_components():
    # Disable SDK OpenTelemetry before importing the optional dependency.
    os.environ["OTEL_SDK_DISABLED"] = "true"
    from mcp.server import MCPServer
    from mcp.types import ToolAnnotations
    from mcp.server.mcpserver.exceptions import ToolError
    return MCPServer, ToolAnnotations, ToolError


def create_server(workspace: Workspace):
    MCPServer, ToolAnnotations, ToolError = _sdk_components()

    server = MCPServer(
        "Artifact Manifest Check",
        instructions=(
            "Read-only file integrity tools for an operator-configured local workspace. "
            "Use relative paths. Choose trusted, stable export folders; never use a whole "
            "home folder or secrets. Results contain relative file names and hashes and "
            "may be sent to your AI host. A saved trusted manifest is necessary to check "
            "historical integrity; direct comparison is not proof of authenticity. "
            f"Configured limits: {workspace.max_files} files and "
            f"{workspace.max_total_bytes} bytes per folder; "
            f"{workspace.max_manifest_bytes} bytes per manifest."
        ),
        log_level="WARNING",
    )
    annotations = ToolAnnotations(
        readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False
    )

    @server.tool(annotations=annotations)
    def snapshot_folder(directory: str) -> dict[str, Any]:
        """Record a folder as a v2 manifest, returned as JSON; writes no files.

        directory is relative to the configured workspace, or "." for that
        workspace. The operator's configured file and byte limits apply.
        """
        try:
            return workspace.snapshot(directory)
        except ScopeError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=annotations)
    def check_folder(directory: str, manifest_path: str, strict: bool = False) -> dict[str, Any]:
        """Compare a folder against an existing trusted v1 or v2 manifest.

        Both paths are workspace-relative. Store the manifest outside the
        checked folder but inside the workspace. strict also checks extras
        for v1. A mismatch is a successful tool invocation with ok=false.
        """
        try:
            return workspace.check(directory, manifest_path, strict)
        except ScopeError as exc:
            raise ToolError(str(exc)) from None

    @server.tool(annotations=annotations)
    def compare_folders(original: str, copy: str) -> dict[str, Any]:
        """Compare two distinct workspace-relative folders without saving a manifest.

        Returns changed, missing, added and unchanged files. Checks only
        the current contents, not historical authenticity. Configured limits
        apply separately to each folder.
        """
        try:
            return workspace.compare(original, copy)
        except ScopeError as exc:
            raise ToolError(str(exc)) from None

    return server


def check_setup(root: Path, **limits: int) -> dict[str, Any]:
    """Inspect configuration and SDK availability without starting stdio."""
    result: dict[str, Any] = {
        "schema": "artifact-mcp-check-v1",
        "ok": False,
        "root": str(root),
        "limits": limits,
        "python_version": sys.version.split()[0],
        "sdk": {"available": False, "expected_version": SDK_VERSION,
                "installed_version": None},
        "errors": [],
    }
    workspace = None
    try:
        workspace = Workspace(root, **limits)
        # Confirm directory access without reading or reporting file contents.
        with os.scandir(workspace.root):
            pass
        result["root"] = str(workspace.root)
        result["limits"] = {
            "max_files": workspace.max_files,
            "max_total_bytes": workspace.max_total_bytes,
            "max_manifest_bytes": workspace.max_manifest_bytes,
        }
    except (ScopeError, OSError) as exc:
        result["errors"].append(str(exc) if isinstance(exc, ScopeError)
                                else "The selected workspace cannot be listed.")
    if sys.version_info < (3, 11):
        result["errors"].append("MCP mode requires Python 3.11 or newer.")
    else:
        try:
            _sdk_components()
            if workspace is not None:
                create_server(workspace)
            result["sdk"]["available"] = True
        except ImportError:
            result["errors"].append("Install the optional MCP extra (pip install '.[mcp]').")
        except Exception as exc:
            result["errors"].append(f"MCP SDK initialization failed ({type(exc).__name__}).")
    try:
        result["sdk"]["installed_version"] = metadata.version("mcp")
    except metadata.PackageNotFoundError:
        pass
    result["ok"] = not result["errors"]
    return result


def positive_integer(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        raise argparse.ArgumentTypeError("must be a positive integer") from None
    if number < 1:
        raise argparse.ArgumentTypeError("must be a positive integer")
    return number


def bounded_integer(value: str, ceiling: int) -> int:
    number = positive_integer(value)
    if number > ceiling:
        raise argparse.ArgumentTypeError(f"must be between 1 and {ceiling}")
    return number


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True,
                        help="absolute path of a dedicated local artifact workspace")
    parser.add_argument("--max-files", type=lambda value: bounded_integer(value, mc.MAX_ENTRIES),
                        default=MAX_SCOPE_FILES,
                        help=f"files per folder (default: %(default)s; maximum: {mc.MAX_ENTRIES})")
    parser.add_argument("--max-total-mib", type=positive_integer,
                        default=MAX_SCOPE_BYTES // (1024 ** 2),
                        help="total file content MiB per folder (default: %(default)s)")
    parser.add_argument("--max-manifest-kib",
                        type=lambda value: bounded_integer(value, mc.MAX_MANIFEST_BYTES // 1024),
                        default=MAX_SCOPE_MANIFEST // 1024,
                        help="manifest KiB limit (default: %(default)s; "
                             f"maximum: {mc.MAX_MANIFEST_BYTES // 1024})")
    parser.add_argument("--check", action="store_true",
                        help="print JSON configuration/SDK diagnostics and exit without starting a server")
    args = parser.parse_args(argv)
    limits = {"max_files": args.max_files,
              "max_total_bytes": args.max_total_mib * 1024 ** 2,
              "max_manifest_bytes": args.max_manifest_kib * 1024}
    if args.check:
        report = check_setup(args.root, **limits)
        print(json.dumps(report, ensure_ascii=True, sort_keys=True))
        return 0 if report["ok"] else 1
    try:
        workspace = Workspace(args.root, **limits)
        if sys.version_info < (3, 11):
            raise ScopeError("MCP mode requires Python 3.11 or newer.")
        try:
            server = create_server(workspace)
        except ImportError:
            raise ScopeError("Install the optional MCP extra (pip install '.[mcp]').") from None
        server.run(transport="stdio")
        return 0
    except ScopeError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
