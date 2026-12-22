# Tasks: ragpack core

**Input**: Design documents from `/specs/001-ragpack-core/` ([plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [data-model.md](data-model.md), [contracts/](contracts/), [quickstart.md](quickstart.md))

**Tests**: requested by the constitution (unit tests for success and failure paths, offline, mocked). One `tests/test_<module>.py` per module; sample repositories are built in `tmp_path` by the fixture in `tests/conftest.py`.

**Organization**: by user story; each story leaves a working, testable increment and updates its own `docs/` page.

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [X] T001 Create `pyproject.toml` (name `ragpack`, `requires-python = ">=3.11"`, dependencies `mcp`, `tree-sitter-language-pack`, `fastembed`; dev group `pytest`; script `ragpack = "ragpack.cli:main"`; src layout) and `src/ragpack/__init__.py` with `__version__ = "0.1.0"`
- [X] T002 [P] Create `.gitignore` (`.venv/`, `__pycache__/`, `assets/`, `dist/`, `build/`, `*.patch`)
- [X] T003 [P] Create `src/ragpack/__main__.py` calling `cli.main()`

## Phase 2: Foundational

- [X] T004 Implement `src/ragpack/paths.py`: `data_dir()` (`%LOCALAPPDATA%\ragpack-data` or `~/.local/share/ragpack`, `RAGPACK_HOME` override), `assets_dir()` (`RAGPACK_ASSETS` or `<repo>/assets`), `pack_dir_for(repo)` = `packs/<name>-<sha256(path)[:8]>`, `resolve_pack(arg)` accepting a pack folder or repository path
- [X] T005 [P] Implement `src/ragpack/profiles.py`: `PROFILES` dict for quick/standard/deep with `max_files`, `max_bytes`, `checks`, `module_pages`, `budget_seconds` exactly as research.md R11
- [X] T006 Implement `src/ragpack/ingest.py`: `list_files(repo, profile)` via `git ls-files -co --exclude-standard -z`; exclude secret files (`.env*`, `*.pem`, `*.key`, `*.pfx`, `*.p12`, `id_rsa*`, `*.jks`, `*.keystore`), binary files (NUL byte in first 8 KB) and files over 1 MB; apply profile limits; return `(files, skipped_paths)`; `revision(repo)` → `{commit, dirty}`; `sha256` per file; raise `ValueError` for a non-git folder
- [X] T007 Implement `src/ragpack/redact.py`: built-in patterns (private key header, `AKIA[0-9A-Z]{16}`, `gh[pousr]_[A-Za-z0-9]{36,}`, `xox[abpr]-…`, `sk-ant-…`, `sk-…`, assignments of `password|passwd|secret|token|api_key|apikey` to a quoted value of 8+ chars); `redact_text(text, extra_lines=set()) -> (text, hits)` replacing whole lines with `[REDACTED:<type>]`
- [X] T008 Create `tests/conftest.py` with fixture `sample_repo(tmp_path)`: git repo with `README.md`, `src/app/main.py` (functions + `if __name__ == "__main__"`), `src/app/util.py`, `tests/test_main.py`, `Makefile` (install/run/test), `requirements.txt` (`requests==2.19.0`), `config.py` holding a fake AWS key built by string concatenation, and a `.env`; committed with a fixed author
- [X] T009 [P] Tests `tests/test_ingest.py` (secret and ignored files excluded, profile limit recorded in skipped, non-git raises) and `tests/test_redact.py` (each pattern redacted, clean text unchanged, extra_lines redacted)

**Checkpoint**: files can be listed and redacted.

## Phase 3: User Story 1 - Scan a repository into a RAG Pack (P1) 🎯 MVP

**Goal**: `ragpack scan` and MCP tools produce a pack; agent or own model writes documents with verified citations.

**Independent Test**: scan `sample_repo`; pack has manifest, codemap, tree doc, pending docs; `write_doc` accepts cited text, rejects bad citations, marks uncited items inferred; no secret value anywhere.

- [X] T010 [US1] Implement `src/ragpack/codemap.py`: `build_codemap(repo, files)` → `{modules, files}` per data-model.md (language from extension, symbols from tree-sitter `function`/`class`/`method` nodes via `get_parser`, fallback to text-only on missing parser, roles and entry points by path heuristics); `render_tree(codemap)` → `docs/tree.md` body (folders with role, languages, file count, lines, markers for entry points/tests/config) plus a Mermaid `graph TD` of modules
- [X] T011 [US1] Implement `src/ragpack/pack.py` core: `Manifest` read/write (`manifest.json` fields from data-model.md, `repo` stores `{name, path_hash}` only, never the absolute path), `write_document(pack, doc_id, title, body, citations, status)` with JSON frontmatter between `---` lines, `read_document`
- [X] T012 [US1] Implement citation check in `src/ragpack/pack.py`: parse `[path:start-end]` / `[path]`; error when the path is not in `manifest.files` or lines exceed the file; prefix uncited paragraphs/list items with `*(inferred)*`; `write_doc(pack, doc_id, title, body)` → `{ok, inferred_items, citation_errors}`, saves only without errors and sets status `written`
- [X] T013 [US1] Implement `scan(repo, profile, out=None)` in `src/ragpack/pack.py`: ingest → redact (gitleaks lines added in US2) → codemap → write `codemap.json`, `docs/tree.md`, manifest with `documents` (overview, architecture, usage, ops, security, top-N `modules/<name>` as `pending`), `briefs` per pending doc (architecture and module briefs require at least one Mermaid diagram, FR-016), budget tracking (`budget.used`, `exceeded`, stop listing remaining stages in `skipped_checks`); rescan marks docs citing changed files `stale` (FR-010)
- [X] T014 [US1] Implement `read_file(pack, repo_path, start, end)` in `src/ragpack/pack.py`: only files in `manifest.files`, redacted, numbered lines, max 400 lines
- [X] T015 [US1] Implement `src/ragpack/llm.py`: `complete(prompt, provider, model)` via `urllib` (Claude Messages API with `ANTHROPIC_API_KEY`, default `claude-sonnet-5-5`; Ollama `/api/chat`); `generate(pack)` writes each pending/stale doc from its brief + codemap + redacted files through `write_doc`, retrying once with citation errors; sets `manifest.writer`
- [X] T016 [US1] Implement `src/ragpack/cli.py` (`argparse`): `scan`, `generate`, `list`, `profiles`, `mcp`; `--json` output; exit codes 0/1/2 per contracts/cli.md
- [X] T017 [US1] Implement `src/ragpack/mcp_server.py` with `MCPServer` (mcp 2.x): `profiles`, `scan`, `get_tree`, `get_codemap`, `read_file`, `write_doc`, `list_packs` per contracts/mcp-tools.md, every text result passed through `redact_text`
- [X] T018 [P] [US1] Tests `tests/test_codemap.py` (symbols found in `main.py`, entry point and test roles, tree contains module), `tests/test_pack.py` (scan writes expected files; fake key absent from every pack file; write_doc ok/error/inferred; rescan marks stale), `tests/test_llm.py` (`urllib.request.urlopen` mocked; generate writes docs)
- [X] T019 [P] [US1] Write `docs/architecture.md` (pipeline + Mermaid), `docs/pack-format.md` (data-model.md content for users), `docs/scan-profiles.md`, `docs/mcp-tools.md` (scan/write tools part)

**Checkpoint**: MVP: a pack can be produced by an agent through MCP or by `ragpack generate`.

## Phase 4: User Story 2 - Security posture section (P2)

**Goal**: findings from gitleaks, OSV-scanner and Semgrep, redaction of gitleaks lines, `security.md`.

**Independent Test**: with scanners mocked, findings carry path, line, severity, advisory; missing tool listed as skipped; no secret value in `findings.json`.

- [X] T020 [US2] Implement `src/ragpack/security.py`: `tool_path(name)` in `assets_dir()/bin` then `PATH`; `run_gitleaks`, `run_osv`, `run_semgrep` with the commands in research.md R6 (subprocess, timeout from remaining budget); normalize to Finding (`severity` one of `critical|high|medium|low|info`, never a secret value); missing/failed tool → `{check, reason}` skipped; built-in redaction hits become `builtin` findings
- [X] T021 [US2] Implement `render_security(findings, skipped)` in `src/ragpack/security.py` → `docs/security.md` (summary counts by severity, table per type, skipped checks section, every row cited `[path:line]`), status `written` without a model
- [X] T022 [US2] Wire security into `scan()` in `src/ragpack/pack.py`: run checks allowed by the profile, pass gitleaks lines to `redact_text(extra_lines=…)`, write `findings.json`; add MCP tool `get_findings` in `src/ragpack/mcp_server.py`
- [X] T023 [P] [US2] Tests `tests/test_security.py` (`subprocess.run` mocked with sample JSON for each tool; missing binary → skipped; severity mapping; no secret in output)
- [X] T024 [P] [US2] Write `docs/security.md` (exclusions, redaction, scanners, skipped checks, offline databases)

## Phase 5: User Story 3 - Agents retrieve from the pack (P2)

**Goal**: chunks, embeddings, hybrid query through CLI and MCP, `llms.txt`.

**Independent Test**: on a pack with written docs, `query("how do I run this project?")` returns the ops chunk in the top 3; an exact symbol name ranks its file chunk first; works with embeddings mocked or absent.

- [X] T025 [US3] Implement `src/ragpack/index.py`: `build_chunks(pack)` (doc sections split at `##` + one chunk per source file with its symbols) → `chunks.jsonl`; `embed(texts)` via fastembed `TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=assets/models, local_files_only=True)`, returning `None` when unavailable → `vectors.npy` or `vector-search` skipped; BM25 in stdlib; `query(pack, question, k)` with reciprocal rank fusion
- [X] T026 [US3] Implement `write_llms(pack)` in `src/ragpack/index.py`: `llms.txt` (title, summary from overview, links to docs) and `llms-full.txt` (all written docs concatenated)
- [X] T027 [US3] Add CLI `index`, `query` in `src/ragpack/cli.py` and MCP `build_index`, `query` in `src/ragpack/mcp_server.py`; `scan` builds the index at its end
- [X] T028 [P] [US3] Tests `tests/test_index.py` (BM25 ranking, symbol query, fusion with mocked vectors, `embed` returning None → BM25 only and skipped recorded, llms files, query over 10,000 synthetic chunks under 1 s)
- [X] T029 [P] [US3] Extend `docs/mcp-tools.md` with query tools and write `docs/retrieval.md`

## Phase 6: User Story 4 - Self-evaluation score (P3)

**Goal**: QA check and report.

**Independent Test**: `eval_check` marks citation match; `eval_record` writes `eval/report.json` with score.

- [X] T030 [US4] Implement `src/ragpack/evaluate.py`: `eval_check(pack, items)` (retrieve top 5 per question; `citation_match` when any retrieved citation path is in the item's evidence paths), `eval_record(pack, verdicts)` (item supported = match and judge `supported`; score = supported/total) → `eval/report.json`
- [X] T031 [US4] Add own-model evaluation `evaluate_with_model(pack, n)` in `src/ragpack/llm.py` (generate questions from redacted source files, judge answers), CLI `eval` in `src/ragpack/cli.py`, MCP `eval_check`, `eval_record` in `src/ragpack/mcp_server.py`
- [X] T032 [P] [US4] Tests `tests/test_evaluate.py`
- [X] T033 [P] [US4] Write `docs/evaluation.md`

## Phase 7: User Story 5 - Write-back (P3)

**Goal**: `.patch` with files under `ragpack/.ai-context/`.

**Independent Test**: patch paths all under `ragpack/.ai-context/`; `git apply --check` passes; target repo unchanged.

- [X] T034 [US5] Implement `src/ragpack/writeback.py`: collect text files of the pack (not `vectors.npy`), plus `AGENTS.md` and `CLAUDE.md` guides pointing to `ragpack/.ai-context/llms.txt`; diff each against the existing file in the target (or empty) with `difflib.unified_diff`, `a/`/`b/` prefixes and `new file mode 100644` headers; write `ragpack-ai-context.patch` next to the pack unless `--patch` given
- [X] T035 [US5] Add CLI `writeback` in `src/ragpack/cli.py` and MCP `write_back` in `src/ragpack/mcp_server.py`
- [X] T036 [P] [US5] Tests `tests/test_writeback.py` (paths prefix, `git apply --check` on `sample_repo`, repo status unchanged)
- [X] T037 [P] [US5] Write `docs/write-back.md`

## Phase 8: Polish & Cross-Cutting

- [X] T038 Implement `scripts/fetch_assets.py` (build time only): download pinned gitleaks, osv-scanner (+ offline DB), Semgrep rules, the embedding model into `assets/models`, tree-sitter parsers via `init([...])`; print what was fetched
- [X] T039 [P] Write short `README.md` (what it is, install, first scan, connect MCP, link to `docs/`) and `docs/development.md` (setup, tests, assets, packaging)
- [X] T040 [P] Update `CLAUDE.md` "Current state" to the new status
- [X] T041 Run `uv run pytest` and quickstart scenarios 1, 2, 4, 5 on a local sample repository; check no function exceeds 50 lines (constitution V); fix failures

## Dependencies

- Setup → Foundational → US1 (MVP) → US2 and US3 (independent of each other) → US4 (needs US3 query) and US5 (needs US1 pack) → Polish.
- Within a story: implementation before its tests run; docs tasks [P] anytime in the story.

## Parallel examples

- US1: T018 and T019 together after T017.
- US2 and US3 can be built in parallel once US1 is done; T023/T024 and T028/T029 are parallel inside their stories.

## Implementation strategy

MVP = Phases 1–3. Then US2 + US3, then US4 + US5, then polish. Each phase ends with `uv run pytest` green.
