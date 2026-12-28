# Tasks: Quick fixes after a repository review

Each task includes its tests for success and failure.

- [x] T1 `pytest-xdist` in the dev group, CI and docs (FR-009)
- [x] T2 One osv-scanner run, SBOM from its result, reuse: `security.py`, `exports.py`, `pack.py` (FR-001, FR-002)
- [x] T3 Fingerprint and `repos --move`, used by Locate: `registry.py`, `cli.py`, `repos.ts` (FR-003, FR-005)
- [x] T4 Partial vectors, heading-only chunks, `llms.txt`, `llms-full.txt`: `index.py` (FR-004, FR-012 to FR-014)
- [x] T5 Roles, entry points, `has_tests`, prompt files: `codemap.py`, `llm.py` (FR-007, FR-016, FR-017)
- [x] T6 INT8 model and its identity: `scripts/fetch_assets.py`, `index.py` (FR-008)
- [x] T7 Links and raw HTML: `pack.ts`, `cli.py` (FR-006)
- [x] T8 API model, `steering.json`, pack format 1.6, `CLAUDE.md` (FR-010, FR-011, FR-015, FR-018)
- [x] T9 Docs: architecture, desktop-app, development, pack-format, retrieval, scan-profiles, security
- [x] T10 Check every acceptance criterion: measurements, benchmark, a 1.5 pack, the real app

## Results (T10, 2026-12-28)

- Tests: 706 passed with `-n 8` (172 s), and 706 passed without workers, run as four groups of files at the same time.
- Rescan of ragpack after one source edit, each in a new process, on a computer that other programs kept 9 to 67% busy: 3.6 to 5.3 s in ten runs, median 4.5 s; two runs were at or above 5 s. The embedding library is now imported while the scanners run.
- First scan: one osv-scanner run; 684 packages and 74 vulnerabilities, equal to the former two runs.
- INT8 model: 33 MB instead of 66 MB; Recall@1 0.736 and MRR 0.903, unchanged.
- Real app: web links (click, middle click, Ctrl+click, Enter), file links, other links and raw HTML checked with a stub browser and editor. Locate was checked through its command in the built sidecar; its folder dialog was not clicked.
- The test of the scan time budget allows 4 s instead of 1 s for starting processes on a busy computer.
