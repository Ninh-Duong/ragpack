# Quickstart: verify feature 006

```bash
uv run ruff check
uv run pytest tests/test_bench.py -q
uv run python -m ragpack.bench                  # keyword-only if assets/models is missing
RAGPACK_ASSETS=<assets folder> uv run python -m ragpack.bench --out bench-report.json
```

`<assets folder>` is a folder filled by `scripts/fetch_assets.py` (parsers and model). Pass it at run time only; never commit it. Run twice and compare the reports: the metrics are identical.
