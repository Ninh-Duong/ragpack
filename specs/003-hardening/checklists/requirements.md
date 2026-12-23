# Requirements checklist: 003-hardening

Traceability: requirement → acceptance criterion → tasks → test file.

| Req | AC | Tasks | Verified by |
|---|---|---|---|
| FR-001 PEM blocks | AC-1 | T007, T008 | tests/test_redact_hardening.py |
| FR-002 scanner ranges | AC-2 | T009–T011 | tests/test_security.py, tests/test_pack.py |
| FR-003 patterns | AC-3 | T007, T008 | tests/test_redact_hardening.py |
| FR-004 references kept | AC-3 | T007, T008 | tests/test_redact_hardening.py |
| FR-005 write_doc redaction | AC-4 | T011 | tests/test_pack.py |
| FR-006 citation classifier | AC-5 | T012, T013 | tests/test_pack.py |
| FR-007 table rows | AC-6 | T012, T013 | tests/test_pack.py |
| FR-008 atomic writes | AC-7 | T005, T006, T015, T017 | tests/test_consistency.py |
| FR-009 locked updates | AC-7 | T005, T006, T014, T015 | tests/test_consistency.py |
| FR-010 chunk status | AC-8 | T014, T016 | tests/test_consistency.py |
| FR-011 staleness | AC-8 | T014, T015 | tests/test_consistency.py |
| FR-012 Claude streaming | AC-9 | T018, T019 | tests/test_llm_cli.py |
| FR-013 Ollama num_ctx | AC-9 | T018, T020 | tests/test_llm_cli.py |
| FR-014 eval JSON | AC-9 | T018, T020 | tests/test_llm_cli.py |
| FR-015 dependency bounds | AC-10 | T022 | review of pyproject.toml |
| FR-016 CI | AC-10 | T003 | .github/workflows/test.yml run |
| FR-017 parser skips | AC-10 | T004 | test run without parser |
| FR-018 list/profiles removed | AC-11 | T021, T023 | tests/test_surface.py |
| FR-019 audit cuts | AC-11 | T024–T030 | line count + full suite |
| FR-020 format 1.1 | AC-12 | T014, T015, T031 | tests/test_consistency.py |

## Spec quality

- [x] No implementation detail in user stories; requirements testable and unambiguous
- [x] Every user story has an independent test
- [x] Clarifications recorded (autonomous session)
- [x] Non-goals name the follow-up features
- [x] Success criteria measurable
