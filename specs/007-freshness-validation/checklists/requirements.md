# Requirements checklist: 007-freshness-validation

Traceability: requirement → acceptance criterion → tasks → test file.

| Req | AC | Tasks | Verified by |
|---|---|---|---|
| FR-001 range hashes on write | AC-1 | T004, T005, T006 | tests/test_freshness.py |
| FR-002 per-range staleness | AC-2 | T004, T007 | tests/test_freshness.py |
| FR-003 re-anchoring | AC-3 | T004, T005, T007 | tests/test_freshness.py |
| FR-004 stale_citations | AC-2 | T004, T007 | tests/test_freshness.py |
| FR-005 legacy file-level, older packs | AC-4 | T004, T007 | tests/test_freshness.py, tests/test_pack.py |
| FR-006 one read per file | AC-5 | T007 | tests/test_incremental.py |
| FR-007 format 1.3 | AC-5 | T007, T014 | tests/test_incremental.py, tests/test_consistency.py |
| FR-008 check report | AC-6 | T008, T009 | tests/test_freshness.py |
| FR-009 repo_root, no content | AC-6 | T008, T009 | tests/test_freshness.py |
| FR-010 exit codes, JSON | AC-6 | T008, T010 | tests/test_freshness.py |
| FR-011 Mermaid errors reject | AC-7 | T011, T012, T013 | tests/test_validate.py |
| FR-012 Mermaid warnings | AC-7 | T011, T012, T013 | tests/test_validate.py |
| FR-013 support warnings | AC-8 | T011, T012, T013 | tests/test_validate.py |
| FR-014 result keys kept | AC-8 | T011, T013 | tests/test_validate.py, tests/test_pack.py |
| FR-015 trailing comma reference | AC-9 | T002, T003 | tests/test_redact_hardening.py |
| SC-003 own diagrams pass | AC-7 | T011 | tests/test_validate.py |

## Spec quality

- [x] No implementation detail in user stories; requirements testable and unambiguous
- [x] Every user story has an independent test
- [x] Clarifications recorded (autonomous session)
- [x] Non-goals stated
- [x] Success criteria measurable
- [x] Constitution Check passes (no new dependency, stdlib only)
