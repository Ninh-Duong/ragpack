# Scan profiles

Choose a profile before each scan (`--profile`, or the `profile` argument of the MCP `scan` tool). Budgets cover the deterministic part of a scan; documents written by a model are not timed.

| Profile | Max files | Max total size | Checks | Module pages | Budget |
|---|---|---|---|---|---|
| quick | 2,000 | 20 MB | gitleaks | 5 largest modules | 1 min |
| standard (default) | 20,000 | 200 MB | gitleaks, OSV-scanner, Semgrep | 15 largest modules | 5 min |
| deep | 100,000 | 1 GB | gitleaks, OSV-scanner, Semgrep | every module | 20 min |

- Files beyond the limits are listed in `manifest.skipped_paths` with the reason.
- Single files over 1 MB, binary files and secret files are always skipped.
- When the budget runs out, the remaining stages are listed in `manifest.skipped_checks` with "profile time budget exceeded" and `manifest.budget.exceeded` is true.

`ragpack profiles` prints the same table from the code (`src/ragpack/profiles.py`); the MCP `scan` tool description summarises it for agents.
