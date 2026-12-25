# Artifact Manifest Check

**Know which files changed, disappeared, or appeared — without uploading your data.**

A small offline utility for checking backups, transferred folders, AI-generated artifacts, and release assets. Use it in a browser, from the command line, or through an optional local AI / MCP adapter. The Python CLI and desktop app require Python 3.10+ and no third-party runtime packages. MCP requires Python 3.11+ and its optional SDK.

[日本語の説明](README.ja.md) · [Examples](EXAMPLES.md) · [Changes](CHANGELOG.md)

## Get started with v0.3.0

| What you want to do | Start here |
| --- | --- |
| Try it immediately | [Open the browser app](https://y194275.github.io/artifact-manifest-check/) |
| Use it entirely offline | Download `ArtifactManifestCheck-web-offline.html` from the [v0.3.0 release](https://github.com/y194275/artifact-manifest-check/releases/tag/v0.3.0), then open the saved file |
| See a known example | Download `ArtifactManifestCheck-demo.zip` from the same release and compare its `original` and `copy` folders |
| Check exported files in a script or CI | Use the CLI below; `check --json` returns a nonzero exit code when differences are found |
| Let a local AI client check a handoff | Follow the [MCP installation and connection guide](MCP.md) |

The demo intentionally contains **one unchanged, one changed, one missing and one added file**. It includes a trusted baseline and the expected JSON report. `ok: false` is the correct result for that sample. No account or API key is required by this utility.

## Optional local AI / MCP integration

Use the read-only MCP adapter from a supported local AI host to create manifests, check a trusted baseline, and compare two export folders. See [MCP setup and limits](MCP.md). The CLI and browser remain independent of this extra.

## Quick start: browser edition

**No Python or installation required.** Open the online app, download the single HTML release asset for offline use, or extract the source ZIP and open [artifact-check.html](artifact-check.html) in a current desktop browser with local file access. The page contains all code and dependencies; after the initial online page load, selected file contents are processed locally with no external assets, network requests or storage.

1. Choose a folder or individual files.
2. Create a snapshot and download the JSON outside the checked folder.
3. Switch to Check a copy, select the copied files and open the trusted JSON.
4. Review changed, missing and added files and optionally download a JSON report.

English/Japanese, responsive layout, light/dark appearance. The browser edition reads the same v1/v2 manifest formats as the Python edition. Strict folder comparisons only cover the files provided by the browser; links, hidden files and empty folders may be omitted. The browser edition accepts files up to 16 GiB (configured limit), 10,000 files and 4 MiB per manifest. Large files are read in chunks of at most 4 MiB with incremental SHA-256, rather than requesting the entire file in memory. Actual browser limits and processing time vary. Use the Python edition for larger files or filesystem-level verification (its file-count and manifest limits still apply). Empty folder selection is not supported in the browser.

### Compare two folders directly

Choose the **Compare folders** tab to compare a copy against its original without creating a saved snapshot first. Select the original folder, select the copied folder and run the comparison. Relative paths are used; the outer folder names can differ. The same JSON result format is available for download. Both folders must contain at least one browser-accessible file. For a backup that may change later, create a trusted saved snapshot instead: direct comparison describes only the two selections as they are now.

### Privacy

The browser computes SHA-256 locally using Web Crypto for small files when available, and bundled @noble/hashes 2.5.1 for incremental hashing and fallback. The application restricts external connections with a hash-pinned Content Security Policy. See [third-party notices](THIRD_PARTY_NOTICES.md) for the pinned dependency and its MIT license. Save the baseline in a trusted location. This is file integrity verification, not proof of authenticity.

## Quick start: desktop app

Download this repository as a ZIP, extract it, and use a Python installation with Tkinter (normally included with the Windows python.org installer). On Windows, double-click `launch-gui.bat`. Or run from the extracted folder:

```sh
python manifest_check.py gui
```

Choose a folder, choose a new JSON file **outside** that folder, and click Create snapshot. Keep the JSON somewhere trustworthy. Later, select the folder and that JSON file and click Check folder. The result lists changed, missing and added files. No files inside the checked folder are modified.

If Tk is unavailable, use the CLI below. On some Linux distributions the Python Tk support must be installed separately. Source-based desktop use requires Python. Windows portable builds, when attached to a release, include their own runtime; extract the entire ZIP and follow its `START-HERE.txt`.

## Quick start: command line

Record a whole folder (including hidden files):

```sh
python manifest_check.py snapshot --root dist --output dist-manifest.json
python manifest_check.py check --root dist dist-manifest.json
```

For selected files only, the original interface remains supported:

```sh
python manifest_check.py create --root dist --output manifest.json report.txt
python manifest_check.py verify --root dist manifest.json
python manifest_check.py check --root dist manifest.json --strict
```

All checks return 0 when the checked files match, 1 for differences or errors, and 2 for invalid command arguments. Folder snapshots record every regular file; selected-file v1 manifests ignore unlisted files unless `check --strict` is used. Empty directories are not recorded. Output files are never overwritten.

### Installation (optional)

From the extracted v0.3.0 source or repository, `python -m pip install .` builds the local package. Alternatively, install the wheel attached to the release. The source build may download setuptools; no third-party runtime dependency is required for CLI/desktop use. After installation:

```sh
artifact-manifest-check --version
artifact-manifest-check gui
```

This is a source repository, not a claim that a package is already published on PyPI.

## For AI agents and CI

Use `check --json` for a deterministic machine-readable report, including a summary and per-file status. The nonzero exit code can stop a handoff when files differ.

```sh
python manifest_check.py check --root dist dist-manifest.json --json
```

The report schema is `artifact-check-report-v1`. See [examples](EXAMPLES.md) for the fields and a GitHub Actions step. The original `artifact-manifest-v1` schema remains supported; whole-folder snapshots use `artifact-manifest-v2` with `scope: directory`. New commands support `--jobs 1` through `--jobs 16` (default 4); performance depends on disk and workload.

## Safety and limitations

Use a stable folder that you control. The tool reads files, but is not a sandbox, backup program, malware scanner, atomic filesystem snapshot, or race-resistant security boundary. It rejects unsupported paths, links/reparse points and special files; an incomplete folder scan fails rather than silently skipping them. Folder snapshots include hidden files and have no implicit exclusions. Check a deliberately selected export folder, not a whole home directory or sensitive workspace. The manifest records relative filenames, sizes and SHA-256 hashes; review it before sharing. A trusted baseline is essential: this tool cannot prove authenticity if an attacker replaces both the files and manifest. There is no digital signature verification.

Limits: 10,000 files, 4 MiB manifest, 50,000 scanned entries and directory depth 64 for folder scans. File bytes are streamed; large files still take time to read. Keep snapshots outside the checked folder to avoid counting them as added files.

### Consistent filenames across editions

CLI, desktop, browser and MCP use the same pinned Unicode 16.0.0 default case-folding table to detect conflicting paths, regardless of the Python or browser Unicode version. Original path strings are retained: filenames are not normalized or renamed. For example, `Straße.txt` and `STRAẞE.txt` conflict, while `I.txt` and `ı.txt` remain distinct. Report ordering uses Unicode code points. A filesystem may impose stricter rules than this application, including normalization or case-insensitivity.

This tightens collision checks for a small set of characters that older Python versions did not yet recognize. Existing v1/v2 schemas remain supported; a baseline containing newly recognized conflicting paths is rejected rather than treated as an unambiguous file set.

## Testing

```sh
python -B -m unittest -v
```

Tests use synthetic temporary fixtures. Hosted CI results are visible under [Actions](https://github.com/y194275/artifact-manifest-check/actions). Please report reproducible issues without including private files or credentials.

## License

MIT. See LICENSE.
