# Changelog

## Unreleased

- Self-contained offline browser app: create and check snapshots with no Python installation.
- English/Japanese responsive interface, filtered results and downloadable JSON.
- Web Crypto SHA-256, strict manifest parser, bounded file reads and hash-pinned CSP.
- Direct two-folder comparison with no saved baseline required, and accessible keyboard tab navigation.
- Incremental SHA-256 using pinned @noble/hashes 2.5.1, 4 MiB reads, a 16 GiB configured per-file limit, byte-level progress and chunk-level cancellation.
- Cross-implementation v1/v2 interoperability tests.
- Browser scope and file-size limitations documented separately from the desktop edition.

## 0.2.0

- Whole-folder snapshots with a distinct v2 schema and detection of added, changed and missing files.
- Structured JSON reports and human-readable summaries, including per-file errors.
- Bounded parallel file hashing; sequential operation remains available.
- Optional English/Japanese desktop GUI and Windows launcher.
- Local package installation via pyproject.toml.
- Existing v1 create/verify behavior retained.
- No change to the MIT license; no runtime network requirement.

## Initial version

- Offline SHA-256 generation and verification for explicitly selected files.
