# Requirements checklist: 006-pack-benchmark

Traceability: requirement → acceptance criterion → tasks → verification.

| Req | AC | Tasks | Verified by |
|---|---|---|---|
| FR-001 three original samples, 3+ languages, no secrets | AC-1 | T002–T004 | tests/test_bench.py (`test_committed_cases_match_their_samples`, `test_samples_have_no_secret_shaped_literals`) |
| FR-002 case files, 6+ questions each | AC-1 | T005 | tests/test_bench.py (`test_committed_cases_match_their_samples`) |
| FR-003 fixed git commit, scan without scanners, write_doc, build | AC-2 | T009 | tests/test_bench.py (`test_run_*`) |
| FR-004 bm25 and hybrid metrics per sample and overall | AC-2 | T007, T009 | tests/test_bench.py (`test_run_reports_bm25_and_skips_hybrid_without_model`, `test_run_measures_hybrid_with_vectors`) |
| FR-005 Recall@k and MRR definitions | AC-2 | T006, T007 | tests/test_bench.py (`test_metrics_on_a_known_ranking`) |
| FR-006 SC-004-style score | AC-2 | T006, T007 | tests/test_bench.py (`test_metrics_on_a_known_ranking`) |
| FR-007 Existence Ratio with missing names, null when none | AC-3 | T008 | tests/test_bench.py (`test_entities_*`, `test_existence_ratio_*`) |
| FR-008 hybrid skipped without model | AC-4 | T009 | tests/test_bench.py (`test_run_reports_bm25_and_skips_hybrid_without_model`) |
| FR-009 offline, writes only in temp (data directory redirected) | AC-5 | T009 | tests/test_bench.py (no `repos.json` in the test data directory) |
| FR-010 no absolute paths in reports | AC-5 | T009 | tests/test_bench.py (`ABS_PATH` check), tests/test_local_paths.py |
| FR-011 docs/evaluation.md | AC-6 | T012 | review of docs/evaluation.md |
| SC-001 deterministic | — | T009, T010 | test runs the tiny benchmark twice; real run twice gave byte-identical reports (research.md R7) |
| SC-002 decision record with measured numbers | — | T010, T011 | research.md R7, R8 |
| SC-003 ≥ 3 samples, ≥ 18 questions | — | T005 | tests/test_bench.py (3 samples, 24 questions) |
| SC-004 suite and ruff pass | — | all | `uv run ruff check`, `uv run pytest -q` |
| NFR-001 < 2 minutes with model | — | T010 | about 60 s (research.md R7) |
| NFR-002 functions ≤ 50 lines, stdlib only | — | T007–T009 | review of src/ragpack/bench.py |

## Spec quality

- [x] Requirements testable and unambiguous; clarifications recorded in spec.md
- [x] No shared module changed (index.py, pack.py, codemap.py untouched)
- [x] Constitution v1.1.0 respected: vector search and the bundled model kept; recommendation left to the user
