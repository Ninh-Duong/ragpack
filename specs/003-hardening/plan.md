# Implementation Plan: Harden the ragpack core

**Branch**: `003-hardening` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/003-hardening/spec.md`

## Summary

Close the secret, citation, consistency and truncation gaps found in feature 001, then guard the code base with ruff and CI and apply the audit cuts. The approach stays inside the existing modules: redaction becomes block-aware and range-aware, the citation checker classifies candidates, pack JSON is written atomically under a lock file, chunks carry the document status, the Claude call streams and checks its stop reason, and Ollama gets a sized `num_ctx`. No new runtime dependency. Pack format 1.0 → 1.1.

## Technical Context

**Language/Version**: Python ≥ 3.11 (CI: 3.11 and 3.13); TypeScript for the one desktop sidecar cut

**Primary Dependencies**: mcp 2.x (`MCPServer`), tree-sitter-language-pack 2.x, fastembed, numpy, keyring; optional anthropic SDK (beta messages with server-side fallbacks); ruff (dev only)

**Storage**: files in the pack folder (`manifest.json`, `chunks.jsonl`, `findings.json`, `codemap.json`, `docs/*.md`) and `repos.json` in the data directory

**Testing**: pytest, offline; model clients mocked; parser-dependent tests skip without the parser

**Target Platform**: Windows 10+ and Linux (macOS best effort)

**Project Type**: library + CLI + MCP server (desktop shell in feature 002)

**Performance Goals**: redaction and locking add ≤ 10% to a `quick` scan of the test sample repository

**Constraints**: standard library only for locking; functions ≤ 50 lines; tests offline

**Scale/Scope**: ~1.8k lines of Python in `src/ragpack/`; 11 modules touched

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.* Constitution v1.1.0.

| Principle | Check | Result |
|---|---|---|
| I. Spec First | `specs/003-hardening/` with spec, clarifications, plan, tasks before code | Pass |
| II. Local-first | No runtime download, no new runtime dependency; ruff in the dev group; Claude/Ollama paths unchanged in who may call them | Pass |
| III. No secrets in packs | Strengthened: PEM blocks, scanner ranges, more patterns, `write_doc` bodies | Pass |
| IV. Standard, reproducible output | Format 1.1 documented in `docs/pack-format.md`; 1.0 packs still load; uncited table rows labeled | Pass |
| V. Simplicity | Stdlib lock (`msvcrt`/`fcntl`), audit cuts reduce code; ruff `PLR0915`-style length guard not added (50-line rule checked in review) | Pass |
| VI. Agent-first | One fewer MCP tool (`profiles` described in `scan`); chunk `status` helps agents judge freshness | Pass |
| Quality gates | English, offline tests for success and failure paths, docs updated in the same change, no local paths in tracked files | Pass |

Re-check after design: Pass (no violations; Complexity Tracking empty).

## System Architecture & Data Flow

```mermaid
graph LR
  repo[(repository)] --> ingest[ingest.list_files]
  ingest --> sec[security.scan<br/>findings + end_line]
  sec --> red[pack._redact_files<br/>ranges + PEM blocks]
  red --> cmap[codemap]
  cmap --> man[manifest 1.1<br/>atomic + locked]
  agent([agent / own model]) -->|write_doc| wd[redact body → check citations → label] --> man
  man --> idx[index.build<br/>chunk.status]
  idx --> q[query → hits with status]
  q --> mcp[MCP _out → redact_text]
  llm[llm.generate] -->|stream, stop check| claude[(Claude)]
  llm -->|num_ctx| ollama[(Ollama)]
```

### Design decisions

1. **Redaction (`redact.py`)**: `redact_text` gains block state: after a `-----BEGIN … PRIVATE KEY-----` line every line is redacted until the `-----END … PRIVATE KEY-----` line (inclusive) or end of text. `extra_lines` already takes a set of line numbers; callers expand ranges. New patterns (whole-line, as today):
   - `url-credentials`: `[a-z][a-z0-9+.-]*://[^:/@\s]+:[^@/\s]{3,}@`
   - `stripe-key`: `\b[rs]k_(live|test)_[A-Za-z0-9]{16,}`
   - `google-api-key`: `\bAIza[0-9A-Za-z_-]{35}`
   - `jwt`: `\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}`
   - `npm-token`: `\bnpm_[A-Za-z0-9]{36}\b`
   - `azure-storage-key`: `AccountKey=[A-Za-z0-9+/=]{40,}`
   - `generic-secret` widened: name (`password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key|client[_-]?secret`) followed by `\w*`, optional closing quote, `\s*[:=]\s*`, then either a quoted literal of ≥ 8 non-space characters or an unquoted literal of ≥ 8 characters that does not start with `$`, `{`, `%`, `<` or `(` and is not an environment lookup. Reference values are excluded by a negative lookahead for `\$|\{\{|os\.environ|os\.getenv|process\.env|env\(|getenv\(`.
2. **Scanner ranges (`security.py`, `pack.py`)**: gitleaks findings record `end_line` (`EndLine`, falling back to `StartLine`); semgrep records `end.line` but only secret findings drive redaction. `_redact_files` adds every line in `line..end_line`. `_cite` renders `[path:line-end_line]`.
3. **`write_doc` body redaction**: body and title go through `redact_text` after `scrub_paths` and before citation checks.
4. **Citation classification (`pack.py`)**: a candidate is checked only when it contains `/` or matches `\.[A-Za-z][A-Za-z0-9]*$` (file extension starting with a letter). `[3.11]`, `[v1.0]`, `[2.0.1]` are skipped. A table data row (`|` line that is not a separator `|---|` and is not the first row of a table) without a citation gets `*(inferred)*` inserted after its first `|`.
5. **Atomic, locked JSON (`jsonio.py`, new, ~40 lines)**: `write_json(path, data)` writes `path.tmp-<pid>-<thread>` then `os.replace`; `locked(path)` is a context manager taking an exclusive lock on `path + ".lock"` (Windows `msvcrt.locking`, POSIX `fcntl.flock`) plus a per-path `threading.Lock`, waiting up to 10 s then raising `TimeoutError` naming the file. `update_json(path, fn, default)` = lock → load → fn → write. Used by `save_manifest`, `write_doc`, `index.build`, `_finish`, `registry.record/remove`.
6. **Staleness (`pack.py`)**: `changed` = files whose hash differs, plus files added or removed. Module documents are stale when any changed file's module equals the document module; other documents keep citation-based staleness.
7. **Chunk status (`index.py`)**: `doc_chunks` copies the manifest status (`written` → `current`, `stale` → `stale`); file chunks are `current`. `query` returns `status`, treating a missing field as `current`.
8. **Claude streaming (`llm.py`)**: `client.beta.messages.stream(...)` with the same parameters, `get_final_message()`; `stop_reason == "max_tokens"` raises `RuntimeError("… stopped at the output token limit …")`; `refusal` as today. `generate` catches per-document `RuntimeError`, records `{"ok": False, "error": …}` and continues.
9. **Ollama context (`llm.py`)**: `options.num_ctx = clamp(round_up(len(prompt)//3 + 4096, 1024), 8192, 32768)`.
10. **Eval JSON**: missing array or invalid JSON raises `ValueError("model reply was not a JSON array of questions")` (CLI exit 1).
11. **Audit cuts**: `list_packs` moves to `registry.py`; CLI `list` and MCP `profiles` removed (profile names and limits summarised in the `scan` tool docstring); `Budget` → `start = time.monotonic()` with `_used(start)`; `repo_root(pack)` public helper replaces `_repo_root` and the two other readers; `clients.set_connection(client, on)`; `now()` shared by registry; `doc_path` everywhere; `write_llms` and `cmd_show` read each document once; write-back `CLAUDE.md` = `@AGENTS.md`; dead codemap name branch removed; `sidecar.ts` one `run(args, input?)`; `set_version.py` one `(file, pattern)` list; `__import__` in tests replaced.
12. **Dependencies**: `mcp>=2.0`, `tree-sitter-language-pack>=2.0`, `fastembed>=0.7`, `numpy>=1.26`, `keyring>=25`; extra `anthropic>=2.22`; dev `ruff>=0.8`.
13. **CI** (`.github/workflows/test.yml`): matrix `windows-latest`, `ubuntu-latest`; `astral-sh/setup-uv`; `uv sync --extra claude`; fetch the Python parser into the default cache (setup step, not a test); `uv run ruff check`; `uv run pytest`.

## Data Models & Interface Contracts

See [data-model.md](data-model.md) and [contracts/](contracts/). Summary:

- Finding: `+ end_line: int | null`
- Chunk: `+ status: "current" | "stale"`; query hit: `+ status`
- Manifest: `pack_format_version: "1.1"`
- `write_doc` result unchanged; `generate` result entries may carry `error`
- CLI: `list` removed; MCP: `profiles` removed

## Project Structure

### Documentation (this feature)

```text
specs/003-hardening/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── cli.md
│   └── mcp-tools.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
src/ragpack/
├── jsonio.py        # new: atomic + locked JSON
├── redact.py        # PEM blocks, patterns, reference exclusions
├── security.py      # end_line, range citations
├── pack.py          # citations, table rows, staleness, write_doc redaction, audit cuts
├── index.py         # chunk status, single document reads
├── registry.py      # locked writes, list_packs, shared now()
├── llm.py           # streaming, max_tokens, num_ctx, eval JSON errors
├── mcp_server.py    # profiles tool removed, list_packs import
├── cli.py           # list removed, repo_root, show reads once
├── clients.py       # set_connection
├── writeback.py     # guide once, repo_root
└── codemap.py       # dead branch removed
scripts/set_version.py
app/src/sidecar.ts
.github/workflows/test.yml
pyproject.toml
docs/{security,pack-format,mcp-tools,retrieval,development}.md
specs/001-ragpack-core/contracts/{cli,mcp-tools}.md
tests/ (test_redact_hardening.py, test_consistency.py, test_llm_cli.py, existing files)
```

**Structure Decision**: single project; one new module (`jsonio.py`) because atomic locked writes are needed by both `pack.py` and `registry.py`, which must not import each other.

## Phased Implementation Strategy

1. **Setup**: ruff config + autofix commit; CI workflow; parser skip guards.
2. **Foundational**: `jsonio.py` with tests; adopt in `save_manifest` and registry.
3. **Parallel lanes** (disjoint files):
   - A secrets: `redact.py`, `security.py`, `tests/test_redact_hardening.py`
   - B core: `pack.py`, `index.py`, `registry.py`, `tests/test_consistency.py`, `tests/test_pack.py`
   - C own model: `llm.py`, `tests/test_llm_cli.py` (llm parts)
   - D surface: `cli.py`, `mcp_server.py`, `clients.py`, `writeback.py`, `codemap.py`, `pyproject.toml`, `scripts/`, `app/src/sidecar.ts`, docs, contracts
   Interfaces fixed up front: finding `end_line`; `redact_text(text, extra_lines)` unchanged signature; `registry.list_packs()`; `pack.repo_root(pack)`; `pack.PACK_FORMAT_VERSION = "1.1"`.
4. **Integration**: merge lanes, full ruff + pytest, manual secret scan (quickstart), converge.

## Risks & Mitigation

| Risk | Mitigation |
|---|---|
| Widened generic pattern redacts ordinary lines (`token_count = compute_tokens()`) | Literal-only rule: unquoted values must not contain `(`; tests with negative cases |
| `msvcrt.locking` locks a byte range and fails immediately | Retry loop with short sleeps up to 10 s; lock file separate from data file |
| `os.replace` fails on Windows while a reader has the file open | Readers open-read-close quickly; retry `os.replace` a few times on `PermissionError` |
| Streaming helper API differs across SDK versions | Lower bound `anthropic>=2.22` (the version the code is tested with); test with a fake client exposing `beta.messages.stream` |
| Lanes edit the same test file | Lane C owns `tests/test_llm_cli.py`; lane D puts its CLI and MCP tests in a new `tests/test_surface.py` |
| Format bump breaks 1.0 packs | Readers default missing fields; test loads a 1.0 manifest |

## Complexity Tracking

None.
