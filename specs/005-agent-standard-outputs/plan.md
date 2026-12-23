# Implementation Plan: Agent-standard outputs and token budgets

**Branch**: `005-agent-standard-outputs` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/005-agent-standard-outputs/spec.md`

## Summary

Add four new modules and keep edits to shared modules additive: `tokens.py` (count, truncate, budget hits and lines), `steering.py` (read `ragpack.toml`, snapshot to `steering.json`, brief suffix, page ids), `exports.py` (SARIF 2.1.0 and CycloneDX SBOM) and `agentfiles.py` (AGENTS.md, SKILL.md, rule files, root pointer). Write-back composes them; scan calls one steering hook and one export hook; the index adds token counts; CLI and MCP gain `max_tokens` and `root_pointer`. No new runtime dependency. Pack format 1.1 → 1.2.

## Technical Context

**Language/Version**: Python ≥ 3.11

**Primary Dependencies**: unchanged (mcp, tree-sitter-language-pack, fastembed, numpy, keyring); `tokenizers` is used only as fastembed's transitive dependency and imported lazily; `tomllib` from the standard library

**Storage**: pack folder gains `findings.sarif`, `sbom.cdx.json`, `steering.json`; documents and chunks gain `tokens`; manifest gains `tokenizer`

**Testing**: pytest, offline, no assets; osv-scanner mocked; tokenizer path tested with a tiny generated `tokenizer.json` when `tokenizers` is importable

**Target Platform**: Windows 10+ and Linux

**Project Type**: library + CLI + MCP server

**Performance Goals**: token counting adds ≤ 10% to `index.build` on the sample repository; SBOM generation shares the profile time budget

**Constraints**: functions ≤ 50 lines; additive edits to `pack.py`, `index.py`, `cli.py`, `mcp_server.py`, `llm.py` (parallel agents edit them)

**Scale/Scope**: 4 new modules (~350 lines), 7 shared modules touched by a few lines each

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.* Constitution v1.1.0.

| Principle | Check | Result |
|---|---|---|
| I. Spec First | spec, clarifications, plan, tasks in `specs/005-agent-standard-outputs/` before code | Pass |
| II. Local-first | tokenizer and osv-scanner are bundled assets; SBOM runs `--offline`; no new dependency; all output redacted | Pass |
| III. No secrets in packs | SARIF has no snippets or line text; fingerprints hash no content; SBOM, steering and agent files redacted and path-scrubbed | Pass |
| IV. Standard, reproducible output | SARIF 2.1.0, CycloneDX 1.5, AGENTS.md, Agent Skills `SKILL.md`; format 1.2 documented; 1.1 loads; deterministic fingerprints | Pass |
| V. Simplicity | stdlib `tomllib`, `hashlib`; reuse `security._run`; no abstraction layers; new modules small | Pass |
| VI. Agent-first | token budgets and agent-standard discovery files are agent-first by design | Pass |
| Quality gates | English, offline tests for success and failure paths, docs updated in the same change | Pass |

FR-012 of feature 001 (write-back only under `ragpack/.ai-context/`) is amended by an opt-in flag, recorded in spec.md and docs/write-back.md. FR-013 of feature 001 (English pack content) is amended by the steering `language`.

Re-check after design: Pass (Complexity Tracking empty).

## System Architecture & Data Flow

```mermaid
graph LR
  toml[ragpack.toml] --> st[steering.snapshot] --> sj[steering.json]
  sj --> br[pack.brief + steering suffix] --> pend[scan pending briefs]
  br --> llm[llm.generate prompt]
  sj --> docs[pages/&lt;id&gt; pending docs]
  sec[findings.json] --> ex[exports.write_exports]
  ex --> sarif[findings.sarif]
  osv[osv-scanner cyclonedx-1-5] --> ex --> sbom[sbom.cdx.json]
  wd[write_document] --> tok[tokens.count] --> fm[frontmatter tokens]
  idx[index.build] --> tok --> ch[chunk tokens + llms.txt counts]
  q[query / read_file] --> bud[tokens.budget_hits / fit_lines]
  pack[(pack)] --> af[agentfiles] --> wb[write_back patch]
  af --> rp[--root-pointer: one root line]
```

### Design decisions

1. **tokens.py**: `count(text)`, `truncate(text, n)`, `method()`; lazily loads `assets/models/**/tokenizer.json` with `tokenizers.Tokenizer.from_file` (cached); any failure → estimate `ceil(len/4)`. `budget_hits(hits, max_tokens)` and `fit_lines(text, max_tokens)` apply budgets to the existing outputs, so `index.query` and `pack.read_file` keep their signatures.
2. **steering.py**: `load(repo) -> (config, warnings)`; `snapshot(repo, pack)` writes `steering.json`; `suffix(pack)`, `page_ids(pack)`, `page_brief(pack, doc_id)`, `language(pack)`. Pages become `pages/<slug>`.
3. **exports.py**: `sarif(findings, ran_tools)`, `fingerprint(...)`, `sbom(repo, timeout)` via `security._run` with `--format cyclonedx-1-5 --offline`; `write_exports(pack, repo, checks, skipped, timeout)` returns extra skipped entries.
4. **agentfiles.py**: `agents_md(pack)`, `skill_md(pack)`, `rule_files(pack)`, `root_pointer(repo)`; write-back merges them and redacts every text.
5. **Shared-module hooks** (additive): `pack.scan` calls `steering.snapshot` and `exports.write_exports`, sets `language` and `tokenizer`; `pack._documents` takes extra page ids; `pack.brief` takes an optional pack; `pack.write_document` adds `tokens`; `pack.summary` adds `steering_warnings`; `index` adds chunk `tokens`, chunk language and `llms.txt` counts; `llm.generate` passes the pack to `brief` and `_relevant_files` gives pages a default selection; CLI `query --max-tokens`, `writeback --root-pointer`; MCP `query`/`read_file` `max_tokens`, `write_back` `root_pointer`.

## Project Structure

```text
src/ragpack/tokens.py       new
src/ragpack/steering.py     new
src/ragpack/exports.py      new
src/ragpack/agentfiles.py   new
src/ragpack/writeback.py    uses agentfiles; root_pointer
src/ragpack/pack.py         hooks (additive)
src/ragpack/index.py        tokens, language, llms.txt counts
src/ragpack/cli.py          --max-tokens, --root-pointer
src/ragpack/mcp_server.py   max_tokens, root_pointer
src/ragpack/llm.py          brief(..., pack); page default files
tests/test_tokens.py, tests/test_steering.py, tests/test_exports.py, tests/test_agentfiles.py   new
docs/ragpack-toml.md        new; write-back, security, pack-format, retrieval, mcp-tools updated
```

## Complexity Tracking

None.
