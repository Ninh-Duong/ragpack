# Scan profiles

Choose a profile before each scan (`--profile`, or the `profile` argument of the MCP `scan` tool). Budgets cover the deterministic part of a scan; documents written by a model are not timed.

| Profile | Max files | Max total size | Checks | Module pages | Budget |
|---|---|---|---|---|---|
| quick | 2,000 | 20 MB | gitleaks | 5 largest modules | 1 min |
| standard (default) | 20,000 | 200 MB | gitleaks, OSV-scanner, Semgrep | 15 largest modules | 5 min |
| deep | 100,000 | 1 GB | gitleaks, OSV-scanner, Semgrep | every module | 20 min |

- Files beyond the limits are listed in `manifest.skipped_paths` with the reason.
- Single files over 1 MB, binary files and secret files are always skipped.
- The budget is one deadline shared by every stage and scanner. Scanners run alongside the file pass; each gets only the time left, is skipped with less than one second left, and is stopped at the deadline ("stopped at the profile time budget").
- When the budget runs out, what was cut is listed in `manifest.skipped_checks`: scanners, `codemap-symbols` (how many files were not parsed; the next scan parses them), `index` and `vector-search` ("profile time budget exceeded"), and `manifest.budget.exceeded` is true.
- Hashing and redaction always finish, so a scan can end slightly after its budget: on the measured sample within 10% (or 1 second).
- gitleaks does not walk git-ignored folders (build outputs, dependency folders): ragpack passes them as path allowlist entries in a temporary config that extends the default or the repository's own `.gitleaks.toml`.
- Rescans are incremental: unchanged files (same sha256) keep their code-map entries and unchanged chunks keep their embeddings, also those finished before a budget ran out; the osv-scanner result is kept while no file that can name a package changed ([security.md](security.md#scanners)); `manifest.incremental` shows the counts.

`ragpack profiles` prints the same table from the code (`src/ragpack/profiles.py`); the MCP `scan` tool description summarises it for agents.
