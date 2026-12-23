# Benchmark samples

Fixed inputs for the offline pack quality benchmark (`uv run python -m ragpack.bench`). See `docs/evaluation.md`.

- `repos/<name>/`: tiny original sample repositories written for this benchmark (no third-party code, no secrets).
- `cases/<name>.json`: reference documents written through `write_doc` and questions with evidence files and answer terms.

Changing a sample or a case changes the measured numbers: record new numbers with the release.
