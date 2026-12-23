# Tasks: Pack quality benchmark

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md)

**Tests**: test first (write, see it fail, implement, see it pass). Each phase ends with `uv run ruff check` and `uv run pytest -q`.

Format: `[ID] [P?] [Story] Description (files)`.

## Phase 1: Setup

- [x] T001 Baseline: `uv run pytest -q` and `uv run ruff check` on master (recorded in research.md R1)

## Phase 2: Samples and cases (US1)

- [x] T002 [P] [US1] Sample `tally` (Python expense tracker CLI) (bench/repos/tally/)
- [x] T003 [P] [US1] Sample `shortlink` (TypeScript URL shortener) (bench/repos/shortlink/)
- [x] T004 [P] [US1] Sample `ratelimit` (Go token bucket) (bench/repos/ratelimit/)
- [x] T005 [US1] Case files: reference documents with citations and ≥ 6 questions each, with evidence files and answer terms (bench/cases/*.json, bench/README.md)

## Phase 3: Benchmark module (US1, US3)

- [x] T006 [US1] Tests: metric functions on a known ranking; case files valid against their samples (every evidence and citation path exists) (tests/test_bench.py)
- [x] T007 [US1] Metric functions `recall_at`, `reciprocal_rank`, `supported`, `aggregate` (src/ragpack/bench.py)
- [x] T008 [US3] Tests + impl: `entities`, `existence_ratio` (2/3 case, null case, tree/security skipped) (tests/test_bench.py, src/ragpack/bench.py)
- [x] T009 [US1] Tests + impl: `prepare` (copy, fixed git commit, scan without scanners, write_doc, build), `measure` (both modes, hybrid skipped without model, measured with mocked `embed`), `run` and `main` (`--out`, `--bench-dir`); report has no absolute path (tests/test_bench.py, src/ragpack/bench.py)

## Phase 4: Measurement and decision (US2)

- [x] T010 [US2] Run the benchmark with the main checkout's assets via `RAGPACK_ASSETS` at run time, twice; record numbers and determinism (specs/006-pack-benchmark/research.md)
- [x] T011 [US2] Decision record on vector search with recommendation (specs/006-pack-benchmark/research.md)

## Phase 5: Docs and convergence

- [x] T012 [P] Update docs/evaluation.md (benchmark, metrics, how to run, first numbers) and the docs index in README/architecture if it lists modules
- [x] T013 Convergence: check each FR/AC against code and tests; update checklist (specs/006-pack-benchmark/checklists/requirements.md)

## Dependencies

T001 → T002–T005 → T006–T009 → T010–T011 → T012–T013. T002–T004 are parallel.
