# Reproducible synthetic example

From the folder containing the script:

```sh
python -c "from pathlib import Path; p=Path('dist'); p.mkdir(exist_ok=True); (p/'report.txt').write_bytes(b'example')"
python manifest_check.py create --root dist --output manifest.json report.txt
python manifest_check.py verify --root dist manifest.json
```

Expected output: OK: 1 file(s) verified.

Then change the sample file and run verification again:

```sh
python -c "from pathlib import Path; Path('dist/report.txt').write_bytes(b'changed')"
python manifest_check.py verify --root dist manifest.json
```

The verifier should report an integrity mismatch and exit 1. The commands operate on a synthetic sample directory: do not use them in a directory containing existing production artifacts or an existing manifest.json. To rerun the first sequence, choose a new empty example directory.

## Whole-folder handoff

Run from the directory above an export folder named `dist`. Keep the trusted manifest outside that folder.

```sh
python manifest_check.py snapshot --root dist --output dist-manifest.json --jobs 4
python manifest_check.py check --root dist dist-manifest.json --json
```

For an AI workflow, pass the trusted manifest through a separately controlled handoff. The consumer checks the received files before using them. An illustrative report after one addition and one missing file:

```json
{
  "schema": "artifact-check-report-v1",
  "ok": false,
  "scope": "directory",
  "extra_files_checked": true,
  "summary": {"unchanged": 0, "changed": 0, "missing": 1, "added": 1, "error": 0},
  "files": [
    {"path": "new.txt", "status": "added"},
    {"path": "report.txt", "status": "missing"}
  ]
}
```

Changed entries include expected/actual byte sizes and SHA-256 values. A fatal malformed-input or incomplete-scan report has `ok: false` and an `error` object instead of a partial summary. JSON output is ASCII-safe UTF-8. Do not ignore the exit status.

## GitHub Actions integration example

After generating and retrieving a trusted manifest from a previous step, use the following in your own workflow. This example assumes the tool is already available in your workspace and your Python installation is ready.

```yaml
- name: Verify received artifacts
  run: python manifest_check.py check --root dist dist-manifest.json --json
```

The step fails on any mismatch or incomplete check. Do not regenerate the baseline from untrusted received files immediately before verification.
