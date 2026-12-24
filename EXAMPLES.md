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
