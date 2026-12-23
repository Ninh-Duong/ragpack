# Tasks: Agent-standard outputs and token budgets

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/)

**Tests**: test first. Every task ends with `uv run pytest <file> -q` green; each phase ends with `uv run ruff check` and `uv run pytest -q`.

Format: `[ID] [P?] [Story] Description (files)`. `[P]` = parallel-safe (different files).

## Phase 1: Setup

- [x] T001 Baseline `uv run pytest -q` (125 passed, recorded in research.md R6)
- [x] T002 Branch `005-agent-standard-outputs` from master

## Phase 2: User Story 2 - Token budgets (P1) — foundational for agent files

- [x] T003 [P] [US2] Tests: estimate is `ceil(len/4)`; tokenizer used when a `tokenizer.json` is found (generated in the test); broken file falls back; `truncate` fits the budget (tests/test_tokens.py)
- [x] T004 [US2] `count`, `truncate`, `method`, lazy tokenizer lookup (src/ragpack/tokens.py)
- [x] T005 [P] [US2] Tests: document frontmatter `tokens`; chunk `tokens`; `llms.txt` per-document counts and total; manifest `tokenizer` (tests/test_tokens.py)
- [x] T006 [US2] `write_document` adds `tokens`; `index.build` adds chunk `tokens`, manifest `tokenizer`, chunk `language`; `write_llms` counts (src/ragpack/pack.py, src/ragpack/index.py)
- [x] T007 [P] [US2] Tests: `budget_hits` sums ≤ budget, truncates a first oversized hit; `fit_lines` whole lines and continuation note; budget ≤ 0 rejected; CLI `--max-tokens` (tests/test_tokens.py)
- [x] T008 [US2] `budget_hits`, `fit_lines`; CLI `query --max-tokens`; MCP `query`/`read_file` `max_tokens` (src/ragpack/tokens.py, src/ragpack/cli.py, src/ragpack/mcp_server.py)
- [x] T009 [US2] `PACK_FORMAT_VERSION = "1.2"`; update the format assertion; 1.1 document without `tokens` still loads and indexes (src/ragpack/pack.py, tests/test_consistency.py)

## Phase 3: User Story 1 - Agent discovery files (P1)

- [x] T010 [P] [US1] Tests: AGENTS.md < 200 lines with doc map, token counts, modules, security summary, focus; module list cut with "and N more"; CLAUDE.md imports; SKILL.md frontmatter rules and references; rule file per module with globs/paths; secret in a document absent from generated files (tests/test_agentfiles.py)
- [x] T011 [US1] `agents_md`, `skill_md`, `rule_files` (src/ragpack/agentfiles.py); write-back uses them and redacts every text (src/ragpack/writeback.py)
- [x] T012 [P] [US1] Tests: default patch paths all under `ragpack/.ai-context/`; root pointer into existing AGENTS.md (one added line), CLAUDE.md (`@` import), new AGENTS.md, already present (no change) (tests/test_agentfiles.py)
- [x] T013 [US1] `root_pointer`; `write_back(..., root_pointer=False)`; CLI `--root-pointer`; MCP `root_pointer` (src/ragpack/agentfiles.py, src/ragpack/writeback.py, src/ragpack/cli.py, src/ragpack/mcp_server.py)

## Phase 4: User Story 3 - SARIF and SBOM (P2)

- [x] T014 [P] [US3] Tests: SARIF structure (version, $schema, runs per tool that ran incl. empty, driver rules, result fields, %SRCROOT%), no `snippet`, no secret value, fingerprints stable when lines shift, region absent without a line (tests/test_exports.py)
- [x] T015 [US3] `sarif`, `fingerprint` (src/ragpack/exports.py)
- [x] T016 [P] [US3] Tests: mocked osv CycloneDX output written scrubbed and redacted; missing tool, not in profile, exit 128 and failure → `sbom` skipped with reason; scan writes both files (tests/test_exports.py)
- [x] T017 [US3] `sbom`, `write_exports`; scan hook (src/ragpack/exports.py, src/ragpack/pack.py)

## Phase 5: User Story 4 - Steering (P2)

- [x] T018 [P] [US4] Tests: valid file parsed; unknown key, wrong type, bad language, invalid TOML, duplicate/invalid page ids, over-long text and too many pages → warnings; secret redacted; missing file → empty config, no warning (tests/test_steering.py)
- [x] T019 [US4] `load`, `snapshot` (src/ragpack/steering.py)
- [x] T020 [P] [US4] Tests: scan pending briefs contain focus/instructions/language; `pages/<id>` pending with its brief and accepted by `write_doc`; manifest and chunk language; `steering_warnings` in the scan result; own-model prompt contains the steering (mocked `complete`) (tests/test_steering.py)
- [x] T021 [US4] Hooks: `scan` snapshot + language; `_documents` extra ids; `brief(..., pack)`; `summary` warnings; `llm.generate` passes the pack, pages get default files (src/ragpack/pack.py, src/ragpack/llm.py)

## Phase 6: Polish

- [x] T022 Docs: write-back.md, security.md, pack-format.md (1.2), retrieval.md, mcp-tools.md, new ragpack-toml.md; amend FR-012/FR-013 notes in specs/001-ragpack-core/spec.md (docs/, specs/001-ragpack-core/spec.md)
- [x] T023 Function length ≤ 50 lines; ruff; full suite; quickstart walk-through on the sample repository
- [x] T024 Convergence audit (this file)

## Convergence (2026-12-23)

Implementation checked against every acceptance criterion.

| AC | Result | Evidence |
|---|---|---|
| AC-1 agent files | met: AGENTS.md (< 200 lines, cut list), CLAUDE.md, SKILL.md, rules per module | tests/test_agentfiles.py, tests/test_surface.py |
| AC-2 root pointer | met: AGENTS.md, CLAUDE.md import, new AGENTS.md, already present, default stays under `ragpack/.ai-context/` | tests/test_agentfiles.py |
| AC-3 redaction | met: secret in a module document, `ragpack.toml`, finding message and SBOM absent from outputs; root pointer refuses to quote a secret as patch context | tests/test_agentfiles.py, tests/test_steering.py, tests/test_exports.py, tests/test_local_paths.py |
| AC-4 token counts | met: frontmatter, chunks, llms.txt, manifest `tokenizer`; tokenizer path with a generated `tokenizer.json`; checked by hand with the real bge tokenizer (no 512 cap) | tests/test_tokens.py |
| AC-5 budgets | met: `query --max-tokens`, MCP `query`/`read_file` `max_tokens` | tests/test_tokens.py |
| AC-6 SARIF | met: structure, one run per tool incl. empty, no snippet/secret, stable fingerprints | tests/test_exports.py |
| AC-7 SBOM | met with mocked osv output; skipped reasons for profile, missing tool, budget, failure, empty BOM | tests/test_exports.py |
| AC-8 steering | met: briefs, own-model prompt, pages, language, warnings | tests/test_steering.py |
| AC-9 format 1.2 | met: 1.1 document without `tokens` still indexes | tests/test_tokens.py, tests/test_consistency.py |

- Quickstart walk-through on a temporary repository: scan reported `steering_warnings` and pending `pages/data-model`; write-back with `--root-pointer` applied cleanly with `git apply` and added one line to the root `AGENTS.md`.
- Real osv-scanner 2.2.3 run: without the bundled OSV database it prints an empty BOM; handled as skipped (research.md R3).
- Tests: 125 → 156, ruff clean, all functions ≤ 50 lines; offline without assets.
- Deviation: SKILL.md and rule files stay under `ragpack/.ai-context/` (users copy or link them into tool folders), per Clarifications.
