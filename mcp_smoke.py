"""Exercise the real optional SDK using a stdio child."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile

os.environ["OTEL_SDK_DISABLED"] = "true"
from mcp import Client, StdioServerParameters


async def smoke():
    with tempfile.TemporaryDirectory(prefix="artifact-mcp-test-") as d:
        root = Path(d).resolve()
        a = root / "original"
        b = root / "copy"
        a.mkdir()
        b.mkdir()
        (a / "same.txt").write_bytes(b"same")
        (a / "missing.txt").write_bytes(b"old")
        (b / "same.txt").write_bytes(b"same")
        (b / "added.txt").write_bytes(b"new")
        server = Path(__file__).resolve().with_name("artifact_mcp.py")
        parameters = StdioServerParameters(
            command=sys.executable,
            args=["-B", str(server), "--root", str(root)],
            cwd=root,
            env={"OTEL_SDK_DISABLED": "true"},
        )
        # The host (not the server) deliberately saves a synthetic baseline.
        async with Client(parameters, read_timeout_seconds=20) as client:
            listed = await client.list_tools()
            assert {tool.name for tool in listed.tools} == {
                "snapshot_folder", "check_folder", "compare_folders"
            }
            for tool in listed.tools:
                assert tool.annotations.read_only_hint is True
            result = await client.call_tool("snapshot_folder", {"directory": "original"})
            assert not result.is_error, result
            manifest = result.structured_content
            assert manifest["schema"] == "artifact-manifest-v2", manifest
            (root / "trusted.json").write_text(json.dumps(manifest), encoding="utf8")
            result = await client.call_tool("check_folder", {
                "directory": "original", "manifest_path": "trusted.json"
            })
            assert not result.is_error and result.structured_content["ok"], result
            result = await client.call_tool("compare_folders", {
                "original": "original", "copy": "copy"
            })
            assert not result.is_error and result.structured_content["summary"] == {
                "unchanged": 1, "changed": 0, "missing": 1, "added": 1, "error": 0
            }, result
            invalid = await client.call_tool("snapshot_folder", {"directory": "../outside"})
            assert invalid.is_error and "portable relative path" in str(invalid.content), invalid
            invalid = await client.call_tool("check_folder", {
                "directory": "copy", "manifest_path": "../outside.json"
            })
            assert invalid.is_error, invalid
            assert not (root / "outside.json").exists()
        print(json.dumps({"state": "MCP_STDIO_SMOKE_PASS", "tools": 3,
                          "snapshot": True, "check": True, "compare": True,
                          "traversal_rejected": True}))


if __name__ == "__main__":
    asyncio.run(smoke())
