# Tasks: Agent-standard outputs and token budgets

**Input**: [spec.md](spec.md), [plan.md](plan.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/)

**Tests**: test first. Every task ends with `uv run pytest <file> -q` green; each phase ends with `uv run ruff check` and `uv run pytest -q`.

Format: `[ID] [P?] [Story] Description (files)`. `[P]` = parallel-safe (different files).

## Phase 1: Setup

- [ ] T001 Baseline `uv run pytest -q` (125 passed, recorded in research.md R6)
- [ ] T002 Branch `005-agent-standard-outputs` from master

## Phase 2: User Story 2 - Token budgets (P1) — foundational for agent files

- [ ] T003 [P] [US2] Tests: estimate is `ceil(len/4)`; tokenizer used when a `tokenizer.json` is found (generated in the test); broken file falls back; `truncate` fits the budget (tests/test_tokens.py)
- [ ] T004 [US2] `count`, `truncate`, `method`, lazy tokenizer lookup (src/ragpack/tokens.py)
- [ ] T005 [P] [US2] Tests: document frontmatter `tokens`; chunk `tokens`; `llms.txt` per-document counts and total; manifest `tokenizer` (tests/test_tokens.py)
- [ ] T006 [US2] `write_document` adds `tokens`; `index.build` adds chunk `tokens`, manifest `tokenizer`, chunk `language`; `write_llms` counts (src/ragpack/pack.py, src/ragpack/index.py)
- [ ] T007 [P] [US2] Tests: `budget_hits` sums ≤ budget, truncates a first oversized hit; `fit_lines` whole lines and continuation note; budget ≤ 0 rejected; CLI `--max-tokens` (tests/test_tokens.py)
- [ ] T008 [US2] `budget_hits`, `fit_lines`; CLI `query --max-tokens`; MCP `query`/`read_file` `max_tokens` (src/ragpack/tokens.py, src/ragpack/cli.py, src/ragpack/mcp_server.py)
- [ ] T009 [US2] `PACK_FORMAT_VERSION = "1.2"`; update the format assertion; 1.1 document without `tokens` still loads and indexes (src/ragpack/pack.py, tests/test_consistency.py)

## Phase 3: User Story 1 - Agent discovery files (P1)

- [ ] T010 [P] [US1] Tests: AGENTS.md < 200 lines with doc map, token counts, modules, security summary, focus; module list cut with "and N more"; CLAUDE.md imports; SKILL.md frontmatter rules and references; rule file per module with globs/paths; secret in a document absent from generated files (tests/test_agentfiles.py)
- [ ] T011 [US1] `agents_md`, `skill_md`, `rule_files` (src/ragpack/agentfiles.py); write-back uses them and redacts every text (src/ragpack/writeback.py)
- [ ] T012 [P] [US1] Tests: default patch paths all under `ragpack/.ai-context/`; root pointer into existing AGENTS.md (one added line), CLAUDE.md (`@` import), new AGENTS.md, already present (no change) (tests/test_agentfiles.py)
- [ ] T013 [US1] `root_pointer`; `write_back(..., root_pointer=False)`; CLI `--root-pointer`; MCP `root_pointer` (src/ragpack/agentfiles.py, src/ragpack/writeback.py, src/ragpack/cli.py, src/ragpack/mcp_server.py)

## Phase 4: User Story 3 - SARIF and SBOM (P2)

- [ ] T014 [P] [US3] Tests: SARIF structure (version, $schema, runs per tool that ran incl. empty, driver rules, result fields, %SRCROOT%), no `snippet`, no secret value, fingerprints stable when lines shift, region absent without a line (tests/test_exports.py)
- [ ] T015 [US3] `sarif`, `fingerprint` (src/ragpack/exports.py)
- [ ] T016 [P] [US3] Tests: mocked osv CycloneDX output written scrubbed and redacted; missing tool, not in profile, exit 128 and failure → `sbom` skipped with reason; scan writes both files (tests/test_exports.py)
- [ ] T017 [US3] `sbom`, `write_exports`; scan hook (src/ragpack/exports.py, src/ragpack/pack.py)

## Phase 5: User Story 4 - Steering (P2)

- [ ] T018 [P] [US4] Tests: valid file parsed; unknown key, wrong type, bad language, invalid TOML, duplicate/invalid page ids, over-long text and too many pages → warnings; secret redacted; missing file → empty config, no warning (tests/test_steering.py)
- [ ] T019 [US4] `load`, `snapshot` (src/ragpack/steering.py)
- [ ] T020 [P] [US4] Tests: scan pending briefs contain focus/instructions/language; `pages/<id>` pending with its brief and accepted by `write_doc`; manifest and chunk language; `steering_warnings` in the scan result; own-model prompt contains the steering (mocked `complete`) (tests/test_steering.py)
- [ ] T021 [US4] Hooks: `scan` snapshot + language; `_documents` extra ids; `brief(..., pack)`; `summary` warnings; `llm.generate` passes the pack, pages get default files (src/ragpack/pack.py, src/ragpack/llm.py)

## Phase 6: Polish

- [ ] T022 Docs: write-back.md, security.md, pack-format.md (1.2), retrieval.md, mcp-tools.md, new ragpack-toml.md; amend FR-012/FR-013 notes in specs/001-ragpack-core/spec.md (docs/, specs/001-ragpack-core/spec.md)
- [ ] T023 Function length ≤ 50 lines; ruff; full suite; quickstart walk-through on the sample repository
- [ ] T024 Convergence audit (this file)
