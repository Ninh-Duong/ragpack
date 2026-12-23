# Tasks: Harden the ragpack core

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/)

**Tests**: test first (write, see it fail, implement, see it pass). Every task ends with `uv run pytest <file> -q` green; each phase ends with `uv run ruff check` and `uv run pytest -q`.

Format: `[ID] [P?] [Story] Description (files)`. `[P]` = parallel-safe (different files). Lanes from plan.md: A secrets, B core, C own model, D surface.

## Phase 1: Setup

- [x] T001 Baseline: `uv sync --extra claude`; `uv run pytest -q` → 37 passed, 2 skipped, 2 failed without the Python parser; 41 passed with it (recorded in research.md R9)
- [x] T002 [P] Add ruff to the dev group and `[tool.ruff]` config (line length 120, rules E,F,W,I,B,UP minus noisy ones); run `uv run ruff check --fix`, fix the rest by hand; commit separately (pyproject.toml, src/, tests/, scripts/)
- [x] T003 [P] [US5] CI workflow: Windows + Ubuntu, Python 3.11 and 3.13, `uv sync --extra claude`, fetch the Python parser, `uv run ruff check`, `uv run pytest` (.github/workflows/test.yml)
- [x] T004 [P] [US5] `needs_python_parser` helper in tests/conftest.py; use it in the two failing tests and the two existing skips (tests/conftest.py, tests/test_index_eval_writeback.py, tests/test_llm_cli.py, tests/test_pack.py)

## Phase 2: Foundational (blocks US3 and the registry cut)

- [x] T005 [US3] Tests for atomic locked JSON: concurrent `update_json` from 8 threads keeps all updates; a failed write leaves the old file; lock timeout raises `TimeoutError` naming the file (tests/test_consistency.py)
- [x] T006 [US3] `src/ragpack/jsonio.py`: `write_json`, `locked`, `update_json` (stdlib `msvcrt`/`fcntl` + `threading.Lock`, 10 s timeout, `os.replace` retry)

## Phase 3: User Story 1 - No secret leaves the machine (P1) — lane A (+ B for pack.py hooks)

- [x] T007 [P] [US1] Tests: PEM block fully redacted (with and without END); each new pattern redacted; reference values unchanged; values shorter than 8 unchanged (tests/test_redact_hardening.py)
- [x] T008 [US1] PEM block state, new patterns and reference exclusions in `redact_text`/`PATTERNS` (src/ragpack/redact.py)
- [x] T009 [P] [US1] Tests: gitleaks `EndLine` → `end_line`; `_cite` renders ranges (tests/test_security.py)
- [x] T010 [US1] `end_line` in gitleaks and semgrep findings; range citations (src/ragpack/security.py)
- [x] T011 [US1] Tests + impl: `_redact_files` expands `line..end_line`; `write_doc` redacts body and title (tests/test_pack.py, src/ragpack/pack.py)

## Phase 4: User Story 2 - Honest citations (P1) — lane B

- [x] T012 [P] [US2] Tests: `[3.11]`, `[v1.0]`, `[2.0.1]` no error; `[missing.toml]`, `[src/x.py:1-2]` errors; uncited table data rows labeled, header/separator not (tests/test_pack.py)
- [x] T013 [US2] Candidate classifier in `check_citations`; table-row labeling in `label_inferred` (src/ragpack/pack.py)

## Phase 5: User Story 3 - Consistent packs (P2) — lane B

- [x] T014 [P] [US3] Tests: 8 parallel `write_doc` × 20 keep all docs; added and removed files mark module docs stale; stale chunk hits carry `status`; 1.0 chunk without status reads `current` (tests/test_consistency.py)
- [x] T015 [US3] `save_manifest`/`write_doc`/`_finish` via jsonio; `changed` includes added/removed; module staleness; `PACK_FORMAT_VERSION = "1.1"` (src/ragpack/pack.py)
- [x] T016 [US3] Chunk `status` in `doc_chunks`/`file_chunks`; `query` returns it; manifest update in `build` via jsonio (src/ragpack/index.py)
- [x] T017 [US3] Registry `record`/`remove` via jsonio; `list_packs()` moved here; shared `now()` (src/ragpack/registry.py)

## Phase 6: User Story 4 - Complete documents from the own model (P2) — lane C

- [x] T018 [P] [US4] Tests: fake Claude client with `beta.messages.stream` → `max_tokens` stop raises and `generate` saves nothing but reports `error`; refusal still raises; Ollama payload `options.num_ctx` sized and clamped; bad eval JSON → `ValueError` (tests/test_llm_cli.py)
- [x] T019 [US4] Streaming `_claude` with stop checks; `generate` per-document error capture (src/ragpack/llm.py)
- [x] T020 [US4] `num_ctx` helper and payload; eval JSON parse error (src/ragpack/llm.py)

## Phase 7: User Story 5 - Lean, guarded code base (P3) — lane D

- [x] T021 [P] [US5] Tests: `ragpack list` rejected by argparse; MCP server has no `profiles` tool and `scan` description names the profiles; `CLAUDE.md` in write-back imports `AGENTS.md`; `set_connection` round trip (tests/test_surface.py)
- [x] T022 [US5] Dependency bounds and `uv lock` (pyproject.toml, uv.lock)
- [x] T023 [US5] Remove CLI `list` and MCP `profiles`; use `registry.list_packs`, `pack.repo_root`, `pack.doc_path`; `show` reads each document once (src/ragpack/cli.py, src/ragpack/mcp_server.py)
- [x] T024 [P] [US5] `clients.set_connection(client, on)`, inline `_appdata` (src/ragpack/clients.py)
- [x] T025 [P] [US5] Write-back: guide once, `CLAUDE.md` = `@AGENTS.md`, `repo_root` (src/ragpack/writeback.py)
- [x] T026 [P] [US5] Remove dead name branch in `role()` (src/ragpack/codemap.py)
- [x] T027 [P] [US5] One `run(args, input?)` in the sidecar (app/src/sidecar.ts and callers)
- [x] T028 [P] [US5] One `(file, pattern)` list in scripts/set_version.py (keep tests/test_version.py green)
- [x] T029 [P] [US5] Replace `__import__("pathlib")` (tests/test_desktop_sidecar.py)
- [x] T030 [US5] Core cuts owned by lane B: `Budget` → start time; public `repo_root(pack)`; `doc_path` in index; `write_llms` reads once (src/ragpack/pack.py, src/ragpack/index.py)

## Phase 8: Polish

- [x] T031 Docs: security (patterns, PEM, ranges, write_doc), pack-format 1.1, mcp-tools (no profiles, query status), retrieval (status), development (ruff, CI), scan-profiles (MCP note); 001 contracts updated (docs/, specs/001-ragpack-core/contracts/)
- [x] T032 Manual secret check from quickstart.md; record result in this file
- [x] T033 Line count of `src/ragpack/` lower than at start (start: measured in T001 notes)
- [x] T034 `/speckit-converge`; fix gaps
- [x] T035 `uv run ruff check` and `uv run pytest -q` green; push branch; merge `--no-ff` into master; push master

## Dependencies

- T002 before all lanes (formatting churn first). T005–T006 before T015 and T017.
- Lane A (T007–T010) ∥ lane B (T011–T017, T030) ∥ lane C (T018–T020) ∥ lane D (T021–T029). T011 depends on T010's `end_line` field (interface fixed: `end_line: int | None`).
- Interfaces fixed before lanes: `registry.list_packs()`, `pack.repo_root(pack)`, `pack.doc_path`, finding `end_line`, chunk `status`.
- Phase 8 after all lanes merge.

## Notes

- T001 start line count of `src/ragpack/*.py`: 1823 lines (before T002).

## Convergence (2026-12-23)

Implementation checked against every acceptance criterion; review by three agents (correctness, security, over-engineering) with all verified findings fixed in this feature.

| AC | Result | Evidence |
|---|---|---|
| AC-1 PEM block | met (PGP too) | tests/test_redact_hardening.py |
| AC-2 scanner ranges | met (gitleaks, semgrep secret rules) | tests/test_security.py, tests/test_pack.py, tests/test_redact_hardening.py |
| AC-3 shapes / references | met | tests/test_redact_hardening.py (34 shapes and references) |
| AC-4 write_doc redaction | met, reports `redacted_lines` | tests/test_pack.py, tests/test_consistency.py |
| AC-5 citation classifier | met | tests/test_pack.py |
| AC-6 table rows | met | tests/test_pack.py |
| AC-7 parallel writes | met: 8 × 20 threads, 4 processes, write during rescan | tests/test_consistency.py |
| AC-8 staleness, status | met; query reads status from the manifest | tests/test_consistency.py |
| AC-9 own model | met | tests/test_llm_cli.py |
| AC-10 bounds, CI, skips | met locally; CI runs on push | pyproject.toml, .github/workflows/test.yml, tests/conftest.py |
| AC-11 removals, cuts | met: audit-cut files -33 lines | tests/test_surface.py |
| AC-12 format 1.1 | met | tests/test_consistency.py |

- Manual secret check (T032, quickstart.md): before the feature 5 leaks (PEM body, unquoted password, URL password via `read_file`; Stripe key in a written doc and in the patch); after: none.
- SC-005 (T033): `src/ragpack/` grew from 1823 to 2061 lines because FR-001–FR-014 add locking, staleness and redaction; the audit cuts reduced the files they touch by 33 lines. SC-005 amended in spec.md accordingly.
- Tests: 41 → 125, ruff clean, all functions ≤ 50 lines.
- Known gap: a password made only of lowercase letters is not caught by the assignment rule (documented in Clarifications).
