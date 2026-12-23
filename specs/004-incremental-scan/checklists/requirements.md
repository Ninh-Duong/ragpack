# Requirements checklist: 004-incremental-scan

Traceability: requirement → acceptance criterion → tasks → test file.

| Req | AC | Tasks | Verified by |
|---|---|---|---|
| FR-001 one read per file | AC-3 | T003, T004, T006 | tests/test_incremental.py |
| FR-002 code-map reuse | AC-1 | T003, T005, T006 | tests/test_incremental.py |
| FR-003 embedding reuse | AC-2 | T003, T007 | tests/test_incremental.py |
| FR-004 incremental counts | AC-1, AC-2 | T003, T006, T007 | tests/test_incremental.py |
| FR-005 same output as full scan | AC-4 | T003, T006 | tests/test_incremental.py |
| FR-006 one deadline for scanners | AC-5 | T008, T010 | tests/test_security.py |
| FR-007 scanners alongside the file pass | AC-5 | T009, T012 | tests/test_incremental.py |
| FR-008 parse stops, hashing continues | AC-6 | T009, T012 | tests/test_incremental.py |
| FR-009 batched embedding stops | AC-6 | T009, T012 | tests/test_incremental.py |
| FR-010 gitleaks skips ignored folders | AC-7 | T008, T010, T011 | tests/test_security.py, research.md R3 |
| FR-011 query cache + invalidation | AC-8 | T013, T015 | tests/test_incremental.py |
| FR-012 same results | AC-8 | T013, T015 | tests/test_incremental.py |
| FR-013 compact, redacted MCP output | AC-9 | T014, T016 | tests/test_surface.py, tests/test_redact_hardening.py |
| FR-014 paged get_codemap | AC-9 | T014, T016 | tests/test_surface.py |
| FR-015 format 1.2, older packs load | AC-10 | T003, T006 | tests/test_incremental.py, tests/test_consistency.py |
| NFR-001/SC-001 rescan < 50% | AC-1 | T018 | research.md |
| NFR-002/SC-002 query p95 | AC-8 | T013, T018 | tests/test_incremental.py, research.md |
| NFR-003/SC-003 budget bound | AC-6 | T009 | tests/test_incremental.py |

## Spec quality

- [x] No implementation detail in user stories; requirements testable and unambiguous
- [x] Every user story has an independent test
- [x] Clarifications recorded (autonomous session)
- [x] Non-goals stated
- [x] Success criteria measurable
- [x] Constitution Check passes (no new dependency, stdlib first)
