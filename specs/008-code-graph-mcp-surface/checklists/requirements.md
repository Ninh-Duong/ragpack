# Requirements checklist: 008-code-graph-mcp-surface

Traceability: requirement → acceptance criterion → tasks → test file.

| Req | AC | Tasks | Verified by |
|---|---|---|---|
| FR-001 import names from the parse | AC-1 | T003, T004 | tests/test_graph.py |
| FR-002 resolution per language | AC-1 | T003, T005 | tests/test_graph.py |
| FR-003 module `depends_on` | AC-1 | T003, T006 | tests/test_graph.py |
| FR-004 reused entries re-resolved | AC-2 | T003, T006 | tests/test_graph.py |
| FR-005 tree diagram and most imported files | AC-3 | T003, T007 | tests/test_graph.py |
| FR-006 deterministic stdlib PageRank | AC-4 | T008, T009 | tests/test_graph.py |
| FR-007 own-model context by rank | AC-4 | T008, T010 | tests/test_graph.py |
| FR-008 changed files vs base | AC-5 | T011, T012 | tests/test_graph.py |
| FR-009 modules, documents, importers, no content | AC-5 | T011, T012 | tests/test_graph.py |
| FR-010 bad base refused, git errors | AC-5 | T011, T012 | tests/test_graph.py |
| FR-011 CLI and MCP impact | AC-5 | T011, T013 | tests/test_graph.py |
| FR-012 get_doc | AC-6 | T014, T015 | tests/test_graph.py |
| FR-013 get_tree alias | AC-6 | T014, T015 | tests/test_graph.py, tests/test_surface.py |
| FR-014 resources, redacted | AC-7 | T014, T016 | tests/test_graph.py |
| FR-015 prompt | AC-7 | T014, T016 | tests/test_graph.py |
| FR-016 format 1.3, older packs load | AC-8 | T003, T006 | tests/test_graph.py, tests/test_incremental.py, tests/test_consistency.py |
| NFR-004/SC-003 < 1 s on 3,000 files | – | T018 | research.md R4 |
| SC-002 own sources resolve | – | T018 | research.md R3 |

## Spec quality

- [x] No implementation detail in user stories; requirements testable and unambiguous
- [x] Every user story has an independent test
- [x] Clarifications recorded (autonomous session), including the `get_tree` decision
- [x] Non-goals stated
- [x] Success criteria measurable
- [x] Constitution Check passes (no new dependency, stdlib first)
