# Research: feature 004

## R1 Baseline

- Test suite before the feature: 125 passed (about 2 minutes on the development machine).
- Pre-feature scan pipeline: each listed file is opened up to four times (8 KB binary check, sha256, redaction, code map); every file is parsed and every chunk embedded on every scan; each scanner receives the whole remaining budget (three scanners can take three budgets); `gitleaks dir <repo>` walks git-ignored folders; each query re-tokenizes every chunk and reloads `vectors.npy`; MCP output is `json.dumps(indent=1)`; the `index` stage skipped by the budget was never written to `skipped_checks` (it was appended after the manifest was saved).

## R2 Measurements (synthetic sample)

Method: `scripts/bench_scan.py` (offline). The sample has 3,002 tracked files (2,400 Python modules in 40 packages, 300 Markdown pages, 300 JSON files, README, `.gitignore`) and a git-ignored `build/` folder of 3,000 generated files. Profile `standard`, bundled assets (`RAGPACK_ASSETS`): gitleaks, OSV-scanner, the Python parser and the `bge-small-en-v1.5` model; Semgrep not installed. Queries: the pack's chunks repeated (with varied words) to 20,000 chunks, vectors tiled to match, 100 queries after one warm-up query, in one process. Windows 11 laptop, Python 3.12. Timings are wall-clock seconds of `pack.scan`.

| Measurement | Before | After |
|---|---|---|
| First scan | 150.2 s | 139.0 s |
| Rescan, no change | 156.0 s | 8.8 s (0 parsed, 3,002 reused; 0 embedded, 3,011 reused) |
| Rescan, one file changed | 154.9 s | 8.9 s (1 parsed, 3,001 reused; 3 embedded, 3,008 reused) |
| Query, first call (builds cache, loads model) | 2,362 ms | 3,056 ms |
| Query p50 (warm, 20,000 chunks, hybrid) | 2,136 ms | 49.5 ms |
| Query p95 (warm, 20,000 chunks, hybrid) | 2,618 ms | 56.8 ms |

- The one-change rescan takes 6% of the first scan (SC-001 target: < 50%); before, every rescan cost as much as a first scan.
- Warm hybrid queries: p95 2,618 ms → 56.8 ms (SC-002 target: < 200 ms). Most of it is embedding the question with the ONNX model; keyword-only queries over 20,000 chunks stay under 200 ms with a wide margin in `tests/test_incremental.py::test_warm_query_p95_under_200ms` (BM25 only).
- A first "before" run overlapped with the test suite on the same machine (first scan 192.5 s, rescans 249.5 s and 268.7 s, query p95 6,437 ms); the table uses a second run without other load, from the pre-feature sources (`git archive master src`).
- The first scan is also faster after the feature: one read per file, scanners in parallel with parsing, and gitleaks no longer walks `build/`.

## R3 gitleaks and ignored folders

- gitleaks 8.28 `dir` mode skips a directory when it matches a global allowlist path, before reading it (debug log: "skipping directory: global allowlist"). Its default config already skips `node_modules`, but not arbitrary ignored folders such as `out/` or `build/`.
- Manual check, scratch repository with an ignored `out/` folder of 3,000 files and one secret-shaped line inside it: without the allowlist 4.4 s and the ignored file reported; with ragpack's config 0.7 s (process start included) and only the tracked file reported. In a direct run, 4.6 s → 15 ms of scanning.
- Patterns are anchored at the repository root because gitleaks runs with `cwd=repo` on `.` (reported paths are relative); with an absolute target, a pattern such as `(^|/)out/` could match a parent folder of the repository and skip everything.
- RE2 rejects an escaped space, which Python's `re.escape` produces; `_dir_pattern` keeps spaces literal.
- Alternatives rejected: copying listed files to a temporary folder (doubles I/O), `gitleaks stdin` per file (one process per file), `git` mode (scans history, not the working tree).

## R4 Decisions

- **Change detection by sha256**, not modification time: the file has to be read once anyway for redaction, which must run on every file every scan (Constitution III). Reading and hashing 3,000 files costs well under a second; parsing and embedding were the expensive parts.
- **Previous index as the embedding cache**: rows of `vectors.npy` align with `chunks.jsonl`, so `sha256(text)` of the previous chunks is the key; no new file.
- **Code-map reuse requires the same format and ragpack version**, so a release that changes the code map rebuilds it.
- **Scanners on a thread, not a process pool**: they are subprocesses already; the thread only waits.
- **Stage names keep their order** (`list`, `security`, `redact`, `codemap`, `index`, `done`) for progress displays; `redact` is reported when the file pass starts and `codemap` when the map is assembled.
- **The budget starts when `scan` is called** (it used to start after the revision check and pack setup).
- **BM25 postings** give the same scores as the previous brute-force scorer (same term order, same `(score, index)` tie order; tested on random documents).
- **Known limits**: one file's parse, the one-time parser load and a single embedding batch cannot be interrupted; hashing and redaction of the remaining files continue after the deadline. A cache stamp is `(mtime_ns, size)`; a rewrite with identical size within one timestamp tick would not be noticed (index builds rewrite both files, so in practice the size or time changes).
