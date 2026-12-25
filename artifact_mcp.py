"""Optional, read-only stdio MCP adapter for an explicitly selected workspace.

The workspace must be stable and controlled by the operator. This adapter
limits ordinary path access, not hostile concurrent filesystem mutations.
No files are written, no commands are executed, and no HTTP server is started.
"""
from __future__ import annotations

import argparse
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

    def __init__(self, root: Path):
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
        if len(paths) > MAX_SCOPE_FILES:
            raise ScopeError("MCP folder limit exceeded: 256 files. Use the CLI for larger sets.")
        total = 0
        for name in paths:
            relative_parts(name)
            p = mc.checked_file(directory, name)
            size = plain_entry(p, False).st_size
            total += size
            if total > MAX_SCOPE_BYTES:
                raise ScopeError("MCP folder limit exceeded: 1 GiB. Use the CLI for larger folders.")

    @staticmethod
    def validate_baseline(manifest: dict) -> None:
        _, entries = mc.validate_entries(manifest)
        if len(entries) > MAX_SCOPE_FILES:
            raise ScopeError("MCP manifest limit exceeded: 256 files.")
        for name in entries:
            relative_parts(name)
        if len(json.dumps(manifest, ensure_ascii=True).encode("utf-8")) > MAX_SCOPE_MANIFEST:
            raise ScopeError("MCP manifest limit exceeded: 512 KiB.")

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
            if plain_entry(baseline, False).st_size > MAX_SCOPE_MANIFEST:
                raise ScopeError("MCP manifest limit exceeded: 512 KiB.")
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


def create_server(workspace: Workspace):
    # Disable SDK OpenTelemetry before importing the optional dependency.
    os.environ["OTEL_SDK_DISABLED"] = "true"
    from mcp.server import MCPServer
    from mcp.types import ToolAnnotations
    from mcp.server.mcpserver.exceptions import ToolError

    server = MCPServer(
        "Artifact Manifest Check",
        instructions=(
            "Read-only file integrity tools for an operator-configured local workspace. "
            "Use relative paths. Choose trusted, stable export folders; never use a whole "
            "home folder or secrets. Results contain relative file names and hashes and "
            "may be sent to your AI host. A saved trusted manifest is necessary to check "
            "historical integrity; direct comparison is not proof of authenticity."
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
        workspace. Limits: 256 files and 1 GiB per folder.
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
        the current contents, not historical authenticity. Max 1 GiB each.
        """
        try:
            return workspace.compare(original, copy)
        except ScopeError as exc:
            raise ToolError(str(exc)) from None

    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True,
                        help="absolute path of a dedicated local artifact workspace")
    args = parser.parse_args(argv)
    try:
        workspace = Workspace(args.root)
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
