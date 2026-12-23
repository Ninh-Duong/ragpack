# Tasks: Fresh and verified pack knowledge

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/)

**Tests**: test first (write, see it fail, implement, see it pass). Each phase ends with `uv run ruff check` and `uv run pytest -q`.

Format: `[ID] [P?] [Story] Description (files)`. `[P]` = parallel-safe (different files).

## Phase 1: Setup

- [x] T001 Baseline: `uv run pytest -q` on the pre-feature code (research.md R1)
- [x] T002 [P] Test: `    tokens: capacity,` in the REFERENCES list (tests/test_redact_hardening.py)
- [x] T003 [P] `_REFERENCE` accepts a trailing comma after numbers and lowercase words (src/ragpack/redact.py)

## Phase 2: User Story 1 - Documents stay fresh while unrelated lines change (P1)

- [x] T004 [US1] Tests: anchors stored on write (null for whole-file); unrelated edit keeps written; insertion above re-anchors body, frontmatter and manifest; changed range → stale with `stale_citations`; removed file → stale; legacy document (no anchors) → file-level stale; module rule kept; nearest match; one replacement pass (tests/test_freshness.py)
- [x] T005 [US1] `range_hash`, `redacted_lines`, `cited_lines`, `anchors_for`, `find_range`, `locate`, `watched`, `check_anchors`, `stale_citations`, `moves`, `apply_moves` (src/ragpack/freshness.py)
- [x] T006 [US1] `write_doc` stores anchors in frontmatter and manifest entry (src/ragpack/pack.py)
- [x] T007 [US1] `_FilePass` watch texts; anchor checks after the redaction merge; `_documents` per-range staleness and `stale_citations`; re-anchoring in `_save_scan`; format 1.3 (src/ragpack/pack.py, tests/test_incremental.py, tests/test_consistency.py)

## Phase 3: User Story 2 - CI fails when the pack no longer matches the code (P2)

- [x] T008 [US2] Tests: fresh pack → ok and exit 0; changed range → stale and exit 1 with `--exit-code`, 0 without; deleted or shortened file → broken; moved → reported, exit 0; legacy document → file sha256; module file changed → stale; JSON keys; no file content or secret in the output (tests/test_freshness.py)
- [x] T009 [US2] `report(pack)` (src/ragpack/freshness.py)
- [x] T010 [US2] `check` subcommand, `--exit-code`, command exit codes in `main` (src/ragpack/cli.py)

## Phase 4: User Story 3 - write_doc catches broken diagrams and unsupported citations (P3)

- [x] T011 [P] [US3] Tests: unknown type, empty block, odd quotes, flowchart brackets → errors; erDiagram, classDiagram blocks, asymmetric nodes, frontmatter, comments → no error; path warnings (file, folder, missing, `<br/>`, URLs); ragpack's tree diagram and every diagram in `docs/` → no errors; support warnings for unrelated citations, none for honest sentences, whole-file citations skipped (tests/test_validate.py)
- [x] T012 [US3] `mermaid(body, files)`, `support(body, cited)` (src/ragpack/validate.py)
- [x] T013 [US3] `write_doc` rejects diagram errors, returns `diagram_errors`, `diagram_warnings`, `support_warnings` (src/ragpack/pack.py, tests/test_pack.py)

## Phase 5: Polish

- [x] T014 [P] Docs: freshness page (range freshness, re-anchoring, `ragpack check`, write-time validation), pack-format (1.3), mcp-tools (write_doc keys), architecture (modules), README docs list, 001 cli contract row (docs/, README.md, specs/001-ragpack-core/contracts/cli.md)
- [x] T015 Function-length AST check; ruff + pytest; research.md results
- [x] T016 Convergence section below

## Convergence (2026-12-23)

Implementation checked against every acceptance criterion. Red phase: `tests/test_freshness.py` against the code before `pack.py` and `cli.py` changed gave 14 failed, 6 passed (the passing ones cover pure helpers written first and rules kept from feature 003: removed file, module rule, one read per file); `tests/test_validate.py` was written after `validate.py` (no separate red run). After implementation all pass.

| AC | Result | Evidence |
|---|---|---|
| AC-1 range hashes on write | met | tests/test_freshness.py::test_write_doc_stores_anchors |
| AC-2 per-range staleness, stale_citations | met | ::test_unrelated_edit_keeps_document_written, ::test_changed_range_marks_stale, ::test_whole_file_citation_keeps_file_level, ::test_removed_file_marks_stale |
| AC-3 re-anchoring | met | ::test_inserted_lines_reanchor_citation (body, frontmatter, manifest, rebuilt chunks), ::test_apply_moves_replaces_in_one_pass, ::test_find_range_prefers_nearest_match, ::test_locate_keeps_citation_form |
| AC-4 legacy and module rules, older packs | met | ::test_document_without_anchors_keeps_file_level_staleness, ::test_module_document_rule_kept; tests/test_validate.py::test_write_doc_without_repository_saves_without_anchors |
| AC-5 one read, format 1.3 | met | ::test_rescan_with_anchors_reads_each_file_once; tests/test_incremental.py::test_each_listed_file_is_read_once; format asserted in tests/test_freshness.py, tests/test_incremental.py, tests/test_consistency.py |
| AC-6 ragpack check | met | ::test_check_fresh_pack, ::test_check_changed_range_fails, ::test_check_moved_citation_passes, ::test_check_broken_citations, ::test_check_legacy_document_uses_file_hash, ::test_check_module_document, ::test_check_prints_no_content, ::test_check_text_output |
| AC-7 Mermaid errors and warnings | met | tests/test_validate.py::test_certain_errors, ::test_valid_diagrams_have_no_errors, ::test_other_types_report_imbalance_as_warning, ::test_node_paths_checked, ::test_ragpack_tree_and_docs_diagrams_pass, ::test_write_doc_rejects_broken_diagram |
| AC-8 support warnings, result keys | met | ::test_unrelated_citation_warns, ::test_honest_sentences_do_not_warn, ::test_support_skips_whole_file_short_and_code, ::test_support_never_quotes_cited_lines, ::test_write_doc_returns_warnings_and_saves; tests/test_pack.py::test_write_doc_checks_citations |
| AC-9 trailing comma reference | met | tests/test_redact_hardening.py::test_reference_values_not_redacted (`    tokens: capacity,`) |

- SC-001: all range cases in tests behave as specified. SC-002: `check --exit-code` 0 on a fresh pack, 1 after a cited range changes (tests run on the CI matrix). SC-003: the tree diagram and every diagram in `docs/` validate without errors. SC-004: honest sentences give no warning; an unrelated citation gives one.
- Tests: 190 → 236 passed; ruff clean; all functions ≤ 50 lines (AST check over `src/ragpack/`; `pack.scan` 48, `write_doc` 28).
- Deviations: (1) `stale_citations` also lists the changed cited files of documents without anchors (useful to agents; the spec was updated). (2) Quote counts reject only in `graph`/`flowchart` diagrams; in other types they are warnings, because free text there may hold any character (spec updated during clarification). (3) Existing behaviour kept: a bracketed node label such as `a[src/missing.py]` inside a Mermaid block is also checked as a citation by the citation check (it was before this feature), so a missing path written that way is a citation error; written as `a(src/missing.py)` it is a diagram warning. (4) `cli.main` now returns a command's own exit code (`return args.func(args) or 0`); other commands still return 0.
- Not met / limits: `ragpack check` does not see files added since the last scan (documented; CI scans first). A change inside a redacted secret line does not make a document stale (hashes come from redacted text by design). The MCP server's instructions text still mentions only `citation_errors` (the MCP server belongs to a parallel feature); the new keys are documented in docs/mcp-tools.md and the 007 contract.
