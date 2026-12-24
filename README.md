# Artifact Manifest Check

A small, offline, standard-library-only tool for making and checking SHA-256 manifests of explicitly selected build artifacts. Useful for maintainers checking release assets, reviewing CI outputs, and exchanging reproducible test evidence without sending files to a service.

## Requirements

Python 3.10 or later. No network connection, credentials, third-party packages, or installation required.

## Quick start

From the directory containing the script, prepare a directory named `dist` with your own sample files. Run:

```sh
python manifest_check.py create --root dist --output manifest.json report.txt
python manifest_check.py verify --root dist manifest.json
python -B -m unittest -v
```

The optional --output argument creates a new UTF-8 JSON file without overwriting existing files. Without it, JSON goes to stdout; save stdout as UTF-8 without a BOM. A successful verification exits 0; errors exit 1; argument errors exit 2. File names are explicit, relative, slash-separated, and portable. The manifest records only selected relative names, byte sizes and SHA-256 digests; it does not contain file contents.

## Limitations and threat model

Use only a stable directory you control. The tool rejects traversal, absolute/nonportable paths, duplicate entries, links and Windows reparse points, but is not a sandbox or a race-resistant security boundary. It cannot prove authenticity: a manifest must be obtained from a trusted source, and an attacker who changes both artifacts and manifest can evade an integrity check. It does not enumerate unlisted files or upload anything. Large artifact files may take time to hash. A manifest can disclose its selected file names and hashes; review it before sharing. The tool is not a substitute for signatures, security scanning or reproducible builds.

## Development

The standalone tests use temporary fixtures. Report bugs with a minimal synthetic example; do not include real secrets or private logs.

## Compatibility

The same 20-test suite has been exercised locally on Windows and Linux with Python 3.10 through 3.14, and on macOS arm64 with Python 3.12. The macOS run skipped one symlink test because the test environment could not create symlinks. Hosted CI results must be checked separately.

## License

See LICENSE for the terms that apply to this standalone tool.
