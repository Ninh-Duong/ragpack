# Tasks: Incremental scans and fast queries

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/)

**Tests**: test first (write, see it fail, implement, see it pass). Each phase ends with `uv run ruff check` and `uv run pytest -q`.

Format: `[ID] [P?] [Story] Description (files)`. `[P]` = parallel-safe (different files).

## Phase 1: Setup

- [ ] T001 Baseline: `uv run pytest -q` and `scripts/bench_scan.py` "before" numbers on the pre-feature code (research.md R1, R2)
- [ ] T002 [P] Bench script: synthetic 3,000-file repository with a git-ignored build folder, scan/rescan timings, padded 20,000-chunk query timings (scripts/bench_scan.py)

## Phase 2: User Story 1 - A rescan does only the work that changed (P1)

- [ ] T003 [US1] Tests: each listed file read once per scan; rescan after one change parses one file and reuses the rest (`manifest.incremental`); incremental code map and chunks equal a full scan; a 1.1 pack rescans as a full scan; format `1.2`; fake embedder receives only changed chunk texts (tests/test_incremental.py)
- [ ] T004 [US1] `list_files(..., on_read)` single read; limits before the read (src/ragpack/ingest.py)
- [ ] T005 [US1] `entry_from_text(path, text, parse)`, `assemble(entries)` (src/ragpack/codemap.py)
- [ ] T006 [US1] `_FilePass`, `_merge_redactions` replacing `_redact_files`; reuse rules; `incremental`; carry `embedding_model`; format 1.2 (src/ragpack/pack.py, tests/test_pack.py)
- [ ] T007 [US1] `_previous_vectors`, `_vectors` reuse by chunk-text sha256; `build` result `embedded`/`reused`; manifest counts (src/ragpack/index.py)

## Phase 3: User Story 2 - Each profile keeps its time budget (P2)

- [ ] T008 [P] [US2] Tests: scanners share one deadline and a scanner gets only the time left; under 1 s left → skipped; timeout reason; gitleaks gets an allowlist config and `cwd=repo`, extends the repository config when present; `ignored_dirs` (tests/test_security.py, tests/test_incremental.py)
- [ ] T009 [US2] Tests: tiny budget with a slow fake scanner and slow parser ends within max(1.1 × B, B + 1 s); `skipped_checks` lists the scanner, `codemap-symbols` and `index`; next scan parses the skipped files; scanners run alongside the file pass (tests/test_incremental.py)
- [ ] T010 [US2] Deadline in `security.scan`, `ignored` parameter, gitleaks config and cwd (src/ragpack/security.py)
- [ ] T011 [US2] `ignored_dirs` (src/ragpack/ingest.py)
- [ ] T012 [US2] Background security thread, deadline-aware file pass, index stage gate, `build(pack, deadline)` batches (src/ragpack/pack.py, src/ragpack/index.py, tests/test_local_paths.py fake signature)

## Phase 4: User Story 3 - Queries answer in under 200 ms (P2)

- [ ] T013 [P] [US3] Tests: postings BM25 equals the previous brute-force scorer on random documents; cached query does not re-tokenize; `build_index` invalidates; stale status still read from the manifest; 20,000-chunk warm p95 < 200 ms (tests/test_incremental.py)
- [ ] T014 [P] [US3] Tests: `_out` compact and redacted; `get_codemap` pages complete, clamped, `next_offset` null at the end (tests/test_surface.py)
- [ ] T015 [US3] `_searcher` cache, postings BM25, unit vectors, cached stale set (src/ragpack/index.py)
- [ ] T016 [US3] Compact `_out`, paged `get_codemap` (src/ragpack/mcp_server.py)

## Phase 5: Polish

- [ ] T017 [P] Docs: pack-format (1.2), scan-profiles (deadline, skipped items, incremental), retrieval (query cache, embedding reuse), mcp-tools (compact, paging), architecture (one pass, background scanners) (docs/)
- [ ] T018 Bench "after" numbers and gitleaks measurement in research.md; function-length AST check; ruff + pytest
- [ ] T019 Convergence section below
