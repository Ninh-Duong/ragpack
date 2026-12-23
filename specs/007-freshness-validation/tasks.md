# Tasks: Fresh and verified pack knowledge

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/)

**Tests**: test first (write, see it fail, implement, see it pass). Each phase ends with `uv run ruff check` and `uv run pytest -q`.

Format: `[ID] [P?] [Story] Description (files)`. `[P]` = parallel-safe (different files).

## Phase 1: Setup

- [ ] T001 Baseline: `uv run pytest -q` on the pre-feature code (research.md R1)
- [ ] T002 [P] Test: `    tokens: capacity,` in the REFERENCES list (tests/test_redact_hardening.py)
- [ ] T003 [P] `_REFERENCE` accepts a trailing comma after numbers and lowercase words (src/ragpack/redact.py)

## Phase 2: User Story 1 - Documents stay fresh while unrelated lines change (P1)

- [ ] T004 [US1] Tests: anchors stored on write (null for whole-file); unrelated edit keeps written; insertion above re-anchors body, frontmatter and manifest; changed range → stale with `stale_citations`; removed file → stale; legacy document (no anchors) → file-level stale; module rule kept; nearest match; one replacement pass (tests/test_freshness.py)
- [ ] T005 [US1] `range_hash`, `redacted_lines`, `cited_lines`, `anchors_for`, `find_range`, `check_anchors`, `remap`, `apply_moves` (src/ragpack/freshness.py)
- [ ] T006 [US1] `write_doc` stores anchors in frontmatter and manifest entry (src/ragpack/pack.py)
- [ ] T007 [US1] `_FilePass` watch texts; anchor checks after the redaction merge; `_documents` per-range staleness and `stale_citations`; re-anchoring in `_save_scan`; format 1.3 (src/ragpack/pack.py, tests/test_incremental.py, tests/test_consistency.py)

## Phase 3: User Story 2 - CI fails when the pack no longer matches the code (P2)

- [ ] T008 [US2] Tests: fresh pack → ok and exit 0; changed range → stale and exit 1 with `--exit-code`, 0 without; deleted or shortened file → broken; moved → reported, exit 0; legacy document → file sha256; module file changed → stale; JSON keys; no file content or secret in the output (tests/test_freshness.py)
- [ ] T009 [US2] `report(pack)` (src/ragpack/freshness.py)
- [ ] T010 [US2] `check` subcommand, `--exit-code`, command exit codes in `main` (src/ragpack/cli.py)

## Phase 4: User Story 3 - write_doc catches broken diagrams and unsupported citations (P3)

- [ ] T011 [P] [US3] Tests: unknown type, empty block, odd quotes, flowchart brackets → errors; erDiagram, classDiagram blocks, asymmetric nodes, frontmatter, comments → no error; path warnings (file, folder, missing, `<br/>`, URLs); ragpack's tree diagram and every diagram in `docs/` → no errors; support warnings for unrelated citations, none for honest sentences, whole-file citations skipped (tests/test_validate.py)
- [ ] T012 [US3] `mermaid(body, files)`, `support(body, cited)` (src/ragpack/validate.py)
- [ ] T013 [US3] `write_doc` rejects diagram errors, returns `diagram_errors`, `diagram_warnings`, `support_warnings` (src/ragpack/pack.py, tests/test_pack.py)

## Phase 5: Polish

- [ ] T014 [P] Docs: freshness page (range freshness, re-anchoring, `ragpack check`, write-time validation), pack-format (1.3), mcp-tools (write_doc keys), architecture (modules), README docs list, 001 cli contract row (docs/, README.md, specs/001-ragpack-core/contracts/cli.md)
- [ ] T015 Function-length AST check; ruff + pytest; research.md results
- [ ] T016 Convergence section below
