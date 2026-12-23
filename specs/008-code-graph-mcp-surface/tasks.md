# Tasks: Code graph and a clearer MCP surface

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/)

**Tests**: every requirement has a test in `tests/test_graph.py`. Each phase ends with `uv run ruff check` and `uv run pytest -q`.

Format: `[ID] [P?] [Story] Description (files)`. `[P]` = parallel-safe (different files).

## Phase 1: Setup

- [x] T001 Baseline `uv run pytest -q` (190 passed) on a clean branch from master
- [x] T002 [P] Read the installed tslp 2.2 `ProcessResult.imports` and mcp 2.3 `resource`/`prompt`/`ResourceSecurity` APIs (research.md R1, R2)

## Phase 2: User Story 1 - An agent sees how the code connects (P1)

- [x] T003 [US1] Tests: Python, JS/TS and Go import names; resolution (relative, ancestors, `src/`, JS suffixes and index files, Go folders, self edge dropped, unresolved ignored); `depends_on`; tree sections deterministic and the no-edge note; scan stores imports; a reused entry picks up a new target without re-parsing; a 1.2 pack rescans in full and gains imports (tests/test_graph.py)
- [x] T004 [US1] `parse_source` (one process call → symbols and import names), `symbols` wrapper, `import_names` on entries (src/ragpack/codemap.py, src/ragpack/graph.py; tests/test_incremental.py patches `parse_source`)
- [x] T005 [US1] `import_names`, `_python_targets`, `_js_targets`, `_go_targets`, `resolve` (src/ragpack/graph.py)
- [x] T006 [US1] `assemble` resolves imports and adds `depends_on`; format 1.3 (src/ragpack/codemap.py, src/ragpack/pack.py one line, tests/test_consistency.py, tests/test_incremental.py)
- [x] T007 [US1] `render_dependencies` appended by `render_tree` (src/ragpack/graph.py, src/ragpack/codemap.py)

## Phase 3: User Story 2 - The own model reads the most important files first (P2)

- [x] T008 [P] [US2] Tests: PageRank sums to 1, ranks the most imported first, is order-independent, ties and graphless packs in path order; own-model context by rank and fallback (tests/test_graph.py)
- [x] T009 [US2] `edges`, `importers`, `pagerank`, `ranked` (src/ragpack/graph.py)
- [x] T010 [US2] `_relevant_files` ordered by rank (src/ragpack/llm.py)

## Phase 4: User Story 3 - An agent checks the impact of a change (P2)

- [x] T011 [US3] Tests: working-tree impact (changed, untracked, modules, documents, importers, no content); base revision; bad bases (option, shell characters, spaces, unknown revision); git failure message; CLI `--json` and exit 1; MCP tool (tests/test_graph.py)
- [x] T012 [US3] `changed_files`, `impact` (src/ragpack/impact.py)
- [x] T013 [US3] `impact` subcommand, additive (src/ragpack/cli.py)

## Phase 5: User Story 4 - A smaller, clearer MCP surface (P3)

- [x] T014 [US4] Tests: `get_doc` equals `get_tree`, unknown, traversal and pending ids; `get_tree` deprecated; resources for a nested document id, `tree`, `llms.txt`, the pack list, redaction of a secret planted in a document, refusal of traversal, dotted and unknown names; prompt listed with steps in order (tests/test_graph.py)
- [x] T015 [US4] `_doc_text`, `get_doc`, `get_tree` alias, `impact` tool, server instructions (src/ragpack/mcp_server.py)
- [x] T016 [US4] `_named_pack`, three resource entries, `write-pending-docs` prompt (src/ragpack/mcp_server.py)

## Phase 6: Polish

- [x] T017 [P] Docs: pack-format (1.3 entry kept separate for merging), mcp-tools (get_doc, impact, resources, prompt, workflow), architecture (graph, impact, modules table), retrieval (repo map for own-model context), cli contract and MCP contract in specs/001 (docs/, specs/001-ragpack-core/contracts/)
- [x] T018 Measurements: resolution on ragpack's own sources and cost on 3,000 files (research.md R3, R4); function-length AST check; ruff + pytest
- [x] T019 Convergence section below

## Convergence (2026-12-23)

Implementation checked against every acceptance criterion.

| AC | Result | Evidence |
|---|---|---|
| AC-1 imports and depends_on | met | tests/test_graph.py::test_python_import_names, ::test_quoted_import_names_for_js_and_go, ::test_resolve_python_relative_absolute_and_src_layout, ::test_resolve_js_relative_and_go_folders, ::test_assemble_adds_module_dependencies_and_tree_diagram |
| AC-2 reused entries re-resolved | met | tests/test_graph.py::test_scan_stores_imports_and_rescans_keep_them (1 file parsed; the unchanged importer gains the new target) |
| AC-3 tree diagram, most imported | met | tests/test_graph.py::test_assemble_adds_module_dependencies_and_tree_diagram, ::test_scan_stores_imports_and_rescans_keep_them |
| AC-4 PageRank and own-model order | met | tests/test_graph.py::test_pagerank_is_deterministic_and_ranks_the_most_imported_first, ::test_pagerank_empty_and_graphless_packs_keep_path_order, ::test_own_model_context_follows_the_repo_map |
| AC-5 impact | met | tests/test_graph.py::test_impact_lists_changed_modules_documents_and_importers, ::test_impact_against_a_base_revision, ::test_impact_rejects_bad_revisions, ::test_impact_cli_and_mcp, ::test_impact_reports_a_missing_git |
| AC-6 get_doc, get_tree alias | met | tests/test_graph.py::test_get_doc_replaces_get_tree |
| AC-7 resources and prompt | met | tests/test_graph.py::test_resources_serve_redacted_documents_and_llms, ::test_write_pending_docs_prompt |
| AC-8 format 1.3, older packs | met | tests/test_graph.py::test_format_1_2_pack_rescans_in_full_and_gains_imports; tests/test_incremental.py, tests/test_consistency.py format assertions |

- SC-001: met (fixture `tests/test_main.py` → `src/app/main.py` in `codemap.json` and the tree diagram). SC-002: every reference to a tracked `ragpack` module resolved (176 of 176; research.md R3). SC-003: 0.10 s + 0.05 s + 0.06 s on 3,040 files (R4). SC-004: 14 tools including `get_doc` and `impact`, 1 resource, 2 templates, 1 prompt.
- Tests: 190 → 211 passed; ruff clean; all functions ≤ 50 lines (AST check over `src/ragpack/`).
- Deviations: (1) tests were written alongside the implementation rather than strictly before it (no recorded red run). (2) `get_tree` is kept as a deprecated alias for one release instead of being dropped. (3) Two existing tests in tests/test_incremental.py now patch `codemap.parse_source` (the function the scan calls) instead of `codemap.symbols`; `symbols` stays public. (4) JavaScript/TypeScript and Go resolution is tested on code-map entries, not through a scan, because their parsers are not installed on the development machine; the name extraction for those languages assumes `source` is the statement text, as it is for Python (research.md R1).
- Not met / limits: resolution is best effort (no `tsconfig` paths, Python path settings or `go.mod`); `impact` reports direct importers only.
