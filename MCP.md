# Local MCP adapter (preview)

Use the same manifest verifier from an MCP-capable local AI development client. The adapter is optional; the browser, desktop application and original CLI do not require MCP.

## Setup

Python 3.11+ is required for MCP. From the source checkout, install into a dedicated virtual environment:

    python -m pip install ".[mcp]"

This installs the official MCP Python SDK 2.4.1 and its dependencies. Installation may download packages; the adapter itself uses local stdio, not a hosted server. No API key is needed by the adapter. Normal costs and usage limits of the AI host still apply.

Choose an absolute path to a dedicated **export workspace**, containing only files you intend your AI host to know about. A possible layout:

    workspace/
      original/
      copy/
      trusted.json

Create a baseline when needed using the existing CLI. Keep it outside the checked folder:

    python manifest_check.py snapshot --root workspace/original --output workspace/trusted.json

Use the absolute path to your installed Python interpreter or the installed entry point. Replace the example paths below with your own.

    artifact-manifest-mcp --root /absolute/path/to/workspace

Equivalent virtual environment launch:

    /absolute/path/to/python -m artifact_mcp --root /absolute/path/to/workspace

On Windows, use the full path to the environment's python.exe and an absolute Windows workspace path. Quote paths containing spaces.

### Codex CLI

    codex mcp add artifact-check -- /absolute/path/to/python -m artifact_mcp --root /absolute/path/to/workspace

### Claude Code

    claude mcp add --transport stdio artifact-check -- /absolute/path/to/python -m artifact_mcp --root /absolute/path/to/workspace

These are documented client configuration commands, not automatic registration. Use your project's normal trust and tool-approval settings. Check the client's MCP list according to its documentation.

- Codex: https://learn.chatgpt.com/docs/extend/mcp
- Claude Code: https://code.claude.com/docs/en/mcp
- SDK: https://py.sdk.modelcontextprotocol.io/

### Tools

| Tool | Inputs | Result |
| --- | --- | --- |
| snapshot_folder | directory | v2 manifest in the response; no files written |
| check_folder | directory, manifest_path, optional strict | v1/v2 verification report |
| compare_folders | original, copy | direct comparison report |

Paths are slash-separated, relative to the configured workspace. Use "." for the workspace itself where appropriate. The manifest path must be outside the checked folder, but within the workspace. Direct comparison requires distinct non-overlapping folders. An ok=false report means a mismatch or per-file errors, not necessarily a failed MCP invocation. A rejected path or invalid baseline produces a tool error.

Example request: "Use artifact-check to compare original and copy. Report changed, missing and added relative paths. Do not edit any files."

### Safety, privacy and limits

The adapter exposes read-only operations and rejects disk-root/home-directory configuration, absolute tool paths, traversal, symlinks/reparse points, overlapping comparison folders and manifests inside checked folders. It does not expose shell commands, file writes, a network listener or file-content retrieval. SDK telemetry is disabled by the server launcher. Each stable folder is limited to 256 files and 1 GiB of file contents; manifests are limited to 512 KiB. Use the original CLI for larger sets.

These are application-level restrictions for operator-controlled stable folders, not an OS sandbox or protection against malicious concurrent filesystem mutations, hard links, or sensitive files deliberately placed inside the workspace. Use filesystem permissions or a dedicated export copy if stronger isolation is needed. Relative file paths, sizes and hashes appear in MCP results and may be transmitted by your AI host; do not select confidential material unless your host and policy allow it. Never treat a direct comparison or a manifest from an untrusted source as proof of authenticity.

### 日本語

Claude CodeやCodexなどから、基準JSON作成・照合・フォルダ比較を直接呼び出すための読み取り専用MCPです。Python 3.11以上と任意のMCP依存ライブラリが必要です。起動時に明示した専用フォルダの内部を対象とし、ファイル書き込み・コマンド実行・HTTPサーバー起動は行いません。AIサービス自体の料金・利用上限は別途適用されます。

1フォルダ256ファイル・合計1GiBまで、基準JSONは512KiBまでです。MCP結果に相対ファイル名・サイズ・ハッシュが含まれるため、秘密情報を含むフォルダを指定しないでください。従来版の機能や形式は変更していません。

## Test

    python -B -m unittest -v
    python -B mcp_smoke.py

The first command includes scope tests without requiring the SDK. The second uses the optional SDK and an actual stdio server subprocess. This preview does not claim end-to-end testing with every AI client.
