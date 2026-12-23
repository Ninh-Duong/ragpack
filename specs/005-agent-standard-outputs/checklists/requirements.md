# Requirements checklist: 005-agent-standard-outputs

Traceability: requirement → acceptance criterion → tasks → test file.

| Req | AC | Tasks | Verified by |
|---|---|---|---|
| FR-001 AGENTS.md | AC-1 | T010, T011 | tests/test_agentfiles.py |
| FR-002 CLAUDE.md | AC-1 | T010, T011 | tests/test_agentfiles.py |
| FR-003 SKILL.md | AC-1 | T010, T011 | tests/test_agentfiles.py |
| FR-004 rule files | AC-1 | T010, T011 | tests/test_agentfiles.py |
| FR-005 root pointer | AC-2 | T012, T013 | tests/test_agentfiles.py |
| FR-006 redaction | AC-3 | T010–T013 | tests/test_agentfiles.py, tests/test_local_paths.py |
| FR-007 tokenizer | AC-4 | T003, T004 | tests/test_tokens.py |
| FR-008 frontmatter/chunk tokens | AC-4 | T005, T006 | tests/test_tokens.py |
| FR-009 llms.txt counts | AC-4 | T005, T006 | tests/test_tokens.py |
| FR-010 query budget | AC-5 | T007, T008 | tests/test_tokens.py |
| FR-011 read_file budget | AC-5 | T007, T008 | tests/test_tokens.py |
| FR-012 SARIF | AC-6 | T014, T015 | tests/test_exports.py |
| FR-013 SBOM | AC-7 | T016, T017 | tests/test_exports.py |
| FR-014 ragpack.toml parse | AC-8 | T018, T019 | tests/test_steering.py |
| FR-015 steering in briefs | AC-8, AC-3 | T020, T021 | tests/test_steering.py |
| FR-016 pages, language | AC-8 | T020, T021 | tests/test_steering.py |
| FR-017 format 1.2 | AC-9 | T009, T022 | tests/test_consistency.py, tests/test_tokens.py |

## Spec quality

- [x] No implementation detail in user stories; requirements testable and unambiguous
- [x] Every requirement maps to an acceptance criterion and a test
- [x] Edge cases listed; non-goals bound the scope
- [x] Amendments to feature 001 (FR-012, FR-013) named in the spec
