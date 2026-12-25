# Local MCP adapter

Use Artifact Manifest Check from a local MCP-capable AI development client. MCP is optional: the offline browser, desktop app and original CLI work without it.

## Before you start

Use Python **3.11 or newer**, Git, and the Codex CLI or Claude Code client you want to connect. This project is **not published on PyPI**; install from the **v0.3.0 source tag** below. The optional extra installs the official MCP Python SDK **2.4.1** and its dependencies into a dedicated virtual environment.

Installation downloads packages. After installation, the adapter communicates through local stdio; it needs no API key or hosted server. Your AI client's normal subscription, costs, usage limits and trust settings still apply.

The examples create two new sibling folders: the source checkout and a small export workspace. Run them from a parent directory where those names are unused, and stop if a command fails. Setup deliberately creates a sample and a saved baseline through the CLI; the MCP tools themselves remain read-only.

## Windows PowerShell

### 1. Install the tagged source and create a sample workspace

```powershell
$artifactWorkspace = Join-Path (Get-Location).Path "artifact-check-workspace"

git clone --branch v0.3.0 --depth 1 https://github.com/y194275/artifact-manifest-check.git
Set-Location artifact-manifest-check
$artifactSource = (Get-Location).Path

py -3 --version
py -3 -m venv .venv
$artifactPython = Join-Path $artifactSource ".venv\Scripts\python.exe"
& $artifactPython -m pip install ".[mcp]"

New-Item -ItemType Directory -Path $artifactWorkspace
New-Item -ItemType Directory -Path (Join-Path $artifactWorkspace "original")
New-Item -ItemType Directory -Path (Join-Path $artifactWorkspace "copy")
Set-Content -Path (Join-Path $artifactWorkspace "original\sample.txt") -Value "Artifact Manifest Check sample." -Encoding utf8
Copy-Item -Path (Join-Path $artifactWorkspace "original\sample.txt") -Destination (Join-Path $artifactWorkspace "copy\sample.txt")

& $artifactPython -m manifest_check snapshot --root (Join-Path $artifactWorkspace "original") --output (Join-Path $artifactWorkspace "trusted.json")
& $artifactPython -m artifact_mcp --root $artifactWorkspace --check
```

Check that `py -3 --version` reports Python 3.11 or newer before creating the environment. No activation script or PowerShell execution-policy change is required.

### 2. Register with your client

Run the block for the client you use. This example uses the sample workspace as the AI project. For another project, change to its directory before registration while retaining the absolute interpreter and export-workspace paths.

**Codex CLI:**

```powershell
Set-Location $artifactWorkspace
codex mcp add artifact-check -- $artifactPython -m artifact_mcp --root $artifactWorkspace
codex mcp get artifact-check
codex
```

**Claude Code:**

```powershell
Set-Location $artifactWorkspace
claude mcp add --scope local --transport stdio artifact-check -- $artifactPython -m artifact_mcp --root $artifactWorkspace
claude mcp get artifact-check
claude
```

Claude's explicit `--scope local` makes this configuration private to you and available in the project where you register it. It does not enable the server in every project.

## macOS and Linux

### 1. Install the tagged source and create a sample workspace

```bash
artifactWorkspace="$(pwd)/artifact-check-workspace"

git clone --branch v0.3.0 --depth 1 https://github.com/y194275/artifact-manifest-check.git
cd artifact-manifest-check
artifactSource="$(pwd)"

python3 --version
python3 -m venv .venv
artifactPython="$artifactSource/.venv/bin/python"
"$artifactPython" -m pip install ".[mcp]"

mkdir "$artifactWorkspace"
mkdir "$artifactWorkspace/original" "$artifactWorkspace/copy"
printf 'Artifact Manifest Check sample.\n' > "$artifactWorkspace/original/sample.txt"
cp "$artifactWorkspace/original/sample.txt" "$artifactWorkspace/copy/sample.txt"

"$artifactPython" -m manifest_check snapshot --root "$artifactWorkspace/original" --output "$artifactWorkspace/trusted.json"
"$artifactPython" -m artifact_mcp --root "$artifactWorkspace" --check
```

Check that `python3 --version` reports Python 3.11 or newer. If your distribution packages `venv` separately, install its Python venv support before this step. The absolute interpreter path makes environment activation unnecessary.

### 2. Register with your client

Run the block for your client. To register from an existing project, change to that project instead of the sample workspace, keeping the two absolute paths.

**Codex CLI:**

```bash
cd "$artifactWorkspace"
codex mcp add artifact-check -- "$artifactPython" -m artifact_mcp --root "$artifactWorkspace"
codex mcp get artifact-check
codex
```

**Claude Code:**

```bash
cd "$artifactWorkspace"
claude mcp add --scope local --transport stdio artifact-check -- "$artifactPython" -m artifact_mcp --root "$artifactWorkspace"
claude mcp get artifact-check
claude
```

## Verify an actual tool call

In the client you started, follow its normal project-trust and tool-approval flow. Ask:

> Use the artifact-check MCP tools. Call snapshot_folder with directory "original", check_folder with directory "copy" and manifest_path "trusted.json", and compare_folders with original "original" and copy "copy". Report the tool results. Do not edit any files.

For the sample above:

- `snapshot_folder` returns a v2 manifest containing `sample.txt`.
- `check_folder` and `compare_folders` return `artifact-check-report-v1`, `ok: true`, and one unchanged file.
- The report counts for changed, missing, added and error are all zero.

Inspect the client's actual tool-use record; a model's textual claim alone does not prove the tools ran.

| Stage | What it establishes | What it does not establish |
| --- | --- | --- |
| `artifact_mcp --check` returns `ok: true` | The selected root, configured limits, Python and SDK initialization are usable in that environment | The AI client is registered or connected |
| `mcp add` succeeds | The client saved a server configuration | The server connected or handled a tool call |
| `mcp get` | The configured interpreter, arguments and available client status can be inspected | Codex configuration output alone is not a connection test; Claude can report pending approval without connecting |
| Client reports connected and lists the three tools | The client can discover this server | A folder operation has completed |
| Actual tool result matches the sample | The named operation worked through that client | Every client, directory and file size has been tested |

If Claude reports pending approval or project trust, complete its normal flow in that project, then repeat the connection and sample checks. If a server with this name already exists, inspect it first and use the client's documented configuration-edit procedure instead of assuming a repeated add will update it.

## Tools and result semantics

| Tool | Inputs | Result |
| --- | --- | --- |
| `snapshot_folder` | `directory` | A v2 manifest in the response; no files written |
| `check_folder` | `directory`, `manifest_path`, optional `strict` | A v1/v2 verification report |
| `compare_folders` | `original`, `copy` | A direct folder-comparison report |

Paths are slash-separated and relative to the configured workspace. The workspace itself can be addressed as `"."` for a snapshot. Keep a trusted manifest **outside the checked folder but inside the workspace**. Direct comparison requires two distinct, non-overlapping folders.

A mismatch or per-file error produces a normal tool result with `ok: false`; inspect `summary` and `files`. An invalid path, malformed baseline or exceeded budget produces an MCP tool error. A snapshot is returned to the host as JSON: it is not automatically saved. Create a durable baseline with the CLI, as in the setup steps.

## Configure larger workloads

The defaults remain conservative, but each server can now use operator-selected limits.

| Server argument | Default | Allowed values |
| --- | --- | --- |
| `--max-files` | 256 files per folder | 1–10,000, matching the CLI's entry ceiling |
| `--max-total-mib` | 1,024 MiB per folder | A positive integer; each comparison folder is checked separately |
| `--max-manifest-kib` | 512 KiB | 1–4,096 KiB, matching the CLI's manifest ceiling |

MiB means 1,048,576 bytes; KiB means 1,024 bytes. Limits include hidden files. Relative tool paths remain limited to 1,024 characters and must satisfy the existing portable-path rules. Increasing limits can increase hashing time and the amount of metadata returned to your AI client.

For **2,000 files, 8,192 MiB and 2,048 KiB**, diagnose the intended configuration:

**PowerShell:**

```powershell
& $artifactPython -m artifact_mcp --root $artifactWorkspace --max-files 2000 --max-total-mib 8192 --max-manifest-kib 2048 --check
```

**macOS/Linux:**

```bash
"$artifactPython" -m artifact_mcp --root "$artifactWorkspace" --max-files 2000 --max-total-mib 8192 --max-manifest-kib 2048 --check
```

To use those limits in a client, include the same three arguments in its saved **server arguments**, after `--root` and its path. A one-off `--check` does not persist settings. Do **not** include `--check` in the registered server command: diagnostic mode exits instead of serving MCP.

### Diagnostic output and exit codes

`--check` prints a single JSON report with schema `artifact-mcp-check-v1`, `ok`, `root`, `limits`, `python_version`, `sdk` and `errors`. The SDK section includes availability, the expected version and the installed version when known. It initializes the SDK but never starts the stdio server or hashes the workspace.

- Exit 0: setup checks passed.
- Exit 1: the root, Python or SDK check failed; read `errors`.
- Exit 2: command-line arguments are invalid; read stderr.

A missing or incompatible SDK is reported with the optional-extra installation instruction. An unavailable root is reported separately. Normal server startup does not emit diagnostic JSON to stdout; stdout remains the MCP transport.

## Read-only behavior and privacy

The server exposes no shell command, file-writing, HTTP-listener or file-content retrieval tools. It rejects disk roots, the user's home directory as a root, absolute tool paths, traversal, symlinks/reparse points, overlapping comparison folders and manifests inside checked folders. The launcher disables SDK OpenTelemetry.

Use a dedicated export workspace containing only files appropriate for your AI host. Results contain relative filenames, sizes and hashes, which the host may transmit to its AI service. Installation and the AI host can use the network even though this adapter's transport is local stdio.

These application checks assume operator-controlled, stable folders. They are not an OS sandbox and do not protect against malicious concurrent filesystem changes, hard links or sensitive files intentionally placed in the workspace. Direct comparison checks current equality; only a separately trusted baseline supports a historical-integrity check. Neither proves who authored the files.

## 日本語の導入ガイド

Python 3.11 以上と Git を用意し、上の OS 別手順で **v0.3.0 のソース**を取得してください。PyPI からのパッケージ名指定ではなく、作成した仮想環境で `pip install ".[mcp]"` を実行します。仮想環境の有効化や HOME・CODEX_HOME の変更は必要ありません。

専用 workspace に `original`、`copy`、`trusted.json` を配置し、まず `--check` で root・上限・Python・SDK を診断します。成功後、Codex または Claude Code に登録して `mcp get artifact-check` を確認し、実際に 3 つのツールを呼び出してください。**診断成功、登録成功、接続成功、ツール実行成功は別の段階です。** Claude の `--scope local` は登録したプロジェクトだけで有効です。

依頼例：「artifact-check の snapshot_folder で original の基準を取得し、check_folder で copy を trusted.json と照合してください。続いて compare_folders で original と copy を比較し、一致・変更・不足・追加の件数を報告してください。ファイルは変更しないでください。」

既定値は 256 ファイル・合計 1 GiB・基準 JSON 512 KiB です。上の 3 引数で調整でき、例では 2,000 ファイル・8 GiB・基準 JSON 2 MiB に増やしています。調整値はクライアントの起動引数にも保存してください。`--check` は診断専用なので、常用する起動引数には含めません。

MCP ツールは読み取り専用ですが、結果のファイル名やハッシュは AI ホストに渡ります。秘密情報を含まない、確認対象の専用フォルダを選んでください。AI サービス側の料金や利用上限は別途適用されます。

## Developer verification

Use the same installed environment from the source checkout.

**PowerShell:**

```powershell
Set-Location $artifactSource
& $artifactPython -B -m unittest -v
& $artifactPython -B mcp_smoke.py
```

**macOS/Linux:**

```bash
cd "$artifactSource"
"$artifactPython" -B -m unittest -v
"$artifactPython" -B mcp_smoke.py
```

The first command includes scope and diagnostic tests without requiring the SDK. The second uses the optional SDK and a real stdio server subprocess. An SDK smoke test is not an end-to-end test of every AI client.

## Client and SDK references

- [Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp)
- [Claude Code MCP configuration and status](https://code.claude.com/docs/en/mcp)
- [Official MCP Python SDK](https://py.sdk.modelcontextprotocol.io/)
- [MCP SDK 2.4.1 release](https://pypi.org/project/mcp/2.4.1/)
