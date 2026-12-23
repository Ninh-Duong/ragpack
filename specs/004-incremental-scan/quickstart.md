# Quickstart: verify feature 004

```bash
uv run ruff check
uv run pytest -q
```

Timings on a synthetic sample (offline; set `RAGPACK_ASSETS` to the bundled assets folder to include gitleaks, OSV-scanner and the embedding model):

```bash
uv run python scripts/bench_scan.py --files 3000 --chunks 20000
```

The script prints the first scan, a rescan with no change, a rescan after one changed file (with `incremental` counts) and query p50/p95 over 20,000 chunks. Expected: the one-change rescan reports `files_parsed: 1` and takes less than half of the first scan; query p95 is under 200 ms.

Manual gitleaks check: in a repository with a git-ignored folder that contains a secret-shaped line, run a scan with gitleaks installed; the secret in the ignored folder is not reported and the scan does not spend time in that folder.

Incremental behaviour: scan a repository, edit one file, scan again, and read `incremental` in `manifest.json`. Delete the pack folder to force a full scan.
