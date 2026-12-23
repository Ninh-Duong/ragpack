# Tasks: Incremental scans and fast queries

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/)

**Tests**: test first (write, see it fail, implement, see it pass). Each phase ends with `uv run ruff check` and `uv run pytest -q`.

Format: `[ID] [P?] [Story] Description (files)`. `[P]` = parallel-safe (different files).

## Phase 1: Setup

- [x] T001 Baseline: `uv run pytest -q` and `scripts/bench_scan.py` "before" numbers on the pre-feature code (research.md R1, R2)
- [x] T002 [P] Bench script: synthetic 3,000-file repository with a git-ignored build folder, scan/rescan timings, padded 20,000-chunk query timings (scripts/bench_scan.py)

## Phase 2: User Story 1 - A rescan does only the work that changed (P1)

- [x] T003 [US1] Tests: each listed file read once per scan; rescan after one change parses one file and reuses the rest (`manifest.incremental`); incremental code map and chunks equal a full scan; a 1.1 pack rescans as a full scan; format `1.2`; fake embedder receives only changed chunk texts (tests/test_incremental.py)
- [x] T004 [US1] `list_files(..., on_read)` single read; limits before the read (src/ragpack/ingest.py)
- [x] T005 [US1] `entry_from_text(path, text, parse)`, `assemble(entries)` (src/ragpack/codemap.py)
- [x] T006 [US1] `_FilePass`, `_merge_redactions` replacing `_redact_files`; reuse rules; `incremental`; carry `embedding_model`; format 1.2 (src/ragpack/pack.py, tests/test_pack.py)
- [x] T007 [US1] `_previous_vectors`, `_vectors` reuse by chunk-text sha256; `build` result `embedded`/`reused`; manifest counts (src/ragpack/index.py)

## Phase 3: User Story 2 - Each profile keeps its time budget (P2)

- [x] T008 [P] [US2] Tests: scanners share one deadline and a scanner gets only the time left; under 1 s left → skipped; timeout reason; gitleaks gets an allowlist config and `cwd=repo`, extends the repository config when present; `ignored_dirs` (tests/test_security.py, tests/test_incremental.py)
- [x] T009 [US2] Tests: tiny budget with a slow fake scanner and slow parser ends within max(1.1 × B, B + 1 s); `skipped_checks` lists the scanner, `codemap-symbols` and `index`; next scan parses the skipped files; scanners run alongside the file pass (tests/test_incremental.py)
- [x] T010 [US2] Deadline in `security.scan`, `ignored` parameter, gitleaks config and cwd (src/ragpack/security.py)
- [x] T011 [US2] `ignored_dirs` (src/ragpack/ingest.py)
- [x] T012 [US2] Background security thread, deadline-aware file pass, index stage gate, `build(pack, deadline)` batches (src/ragpack/pack.py, src/ragpack/index.py, tests/test_local_paths.py fake signature)

## Phase 4: User Story 3 - Queries answer in under 200 ms (P2)

- [x] T013 [P] [US3] Tests: postings BM25 equals the previous brute-force scorer on random documents; cached query does not re-tokenize; `build_index` invalidates; stale status still read from the manifest; 20,000-chunk warm p95 < 200 ms (tests/test_incremental.py)
- [x] T014 [P] [US3] Tests: `_out` compact and redacted; `get_codemap` pages complete, clamped, `next_offset` null at the end (tests/test_surface.py)
- [x] T015 [US3] `_searcher` cache, postings BM25, unit vectors, cached stale set (src/ragpack/index.py)
- [x] T016 [US3] Compact `_out`, paged `get_codemap` (src/ragpack/mcp_server.py)

## Phase 5: Polish

- [x] T017 [P] Docs: pack-format (1.2), scan-profiles (deadline, skipped items, incremental), retrieval (query cache, embedding reuse), mcp-tools (compact, paging), architecture (one pass, background scanners) (docs/)
- [x] T018 Bench "after" numbers and gitleaks measurement in research.md; function-length AST check; ruff + pytest
- [x] T019 Convergence section below

## Convergence (2026-12-23)

Implementation checked against every acceptance criterion. Red phase: the new tests run against the pre-feature sources gave 17 failed, 13 passed (the passing ones are equivalence guards: incremental equals full scan, postings BM25 equals the old scorer, and existing behaviour); after implementation all pass.

| AC | Result | Evidence |
|---|---|---|
| AC-1 rescan parses one file | met | tests/test_incremental.py::test_rescan_parses_only_the_changed_file; research.md R2 (1 parsed, 3,001 reused) |
| AC-2 only changed chunks embedded | met | tests/test_incremental.py::test_rescan_embeds_only_changed_chunks, ::test_vectors_not_reused_for_another_model; R2 (3 embedded, 3,008 reused) |
| AC-3 one read per file | met | tests/test_incremental.py::test_each_listed_file_is_read_once (counts every `open` of each listed file) |
| AC-4 incremental = full; older packs rescan | met | tests/test_incremental.py::test_incremental_scan_equals_full_scan, ::test_older_format_pack_rescans_in_full |
| AC-5 one deadline, scanners alongside | met | tests/test_security.py::test_scanners_share_one_deadline, ::test_scanner_timeout_reports_budget; tests/test_incremental.py::test_scan_passes_ignored_dirs_and_runs_scanners_alongside |
| AC-6 budget bound and skipped items | met in tests (3 s budget, slow scanner and parser: wall ≤ 4 s) with one caveat: the one-time parser load and a single file's parse are not interruptible, so the test warms the parser first | tests/test_incremental.py::test_budget_holds_and_reports_what_it_skipped, ::test_embedding_stops_at_the_deadline |
| AC-7 gitleaks skips ignored folders | met | tests/test_security.py gitleaks tests; research.md R3 (real gitleaks 8.28: ignored secret not reported, 4.4 s → 0.7 s) |
| AC-8 query p95, cache invalidation, same results | met: hybrid p95 56.8 ms over 20,000 chunks; BM25-only test p95 < 200 ms | tests/test_incremental.py::test_warm_query_p95_under_200ms, ::test_query_cache_reused_and_invalidated, ::test_postings_bm25_matches_reference; R2 |
| AC-9 compact redacted output, paging | met | tests/test_surface.py::test_mcp_output_is_compact_and_redacted, ::test_get_codemap_pages; tests/test_redact_hardening.py::test_redact_value_sees_through_json_escaping |
| AC-10 format 1.2, older packs load | met | tests/test_incremental.py::test_older_format_pack_rescans_in_full; tests/test_consistency.py::test_format_1_0_chunk_reads_current |

- SC-001: one-change rescan 154.9 s before, 8.9 s after (6% of the 139.0 s first scan). SC-002: p95 2,618 ms before, 56.8 ms after. SC-003: budget test. SC-004: compact output has no indentation or separator spaces.
- Tests: 125 → 146 passed; ruff clean; all functions ≤ 50 lines (AST check over `src/ragpack/` and the bench script).
- Fixed on the way: a budget-skipped `index` stage was never recorded in `skipped_checks`; the budget now also covers the revision check and pack setup.
- Deviations: (1) a binary file past a profile limit is now reported with the limit reason instead of "binary" (files past a limit are no longer opened). (2) The `redact` and `codemap` progress stages keep their names and order but now mark the start of the file pass and the assembly of the map. (3) `get_codemap` returns a paged object instead of a bare list (contract in contracts/mcp-tools.md). (4) No CLI flag for a forced full scan (the CLI belongs to a parallel feature); deleting the pack folder forces one.
- Not met / limits: hashing and redaction of the remaining files, one file's parse, the parser load and a running embedding batch can push a scan past its budget; on the measured sample and in tests the 10% (or 1 s) bound held.
