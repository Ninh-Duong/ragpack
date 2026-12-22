# Implementation Plan: ragpack core

**Branch**: `001-ragpack-core` | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/001-ragpack-core/spec.md`

## Summary

A Python package `ragpack` scans a local git repository into a versioned RAG Pack. Deterministic work (file listing, secret redaction, security scanners, tree-sitter code map, folder tree, security document, hybrid index) runs in ragpack. Prose documents are written by the connected agent through MCP tools, or optionally by ragpack's own model. Agents query the pack through MCP or the CLI; a `.patch` carries the pack into the target repository under `ragpack/.ai-context/`. Decisions and sources: [research.md](research.md).

## Technical Context

**Language/Version**: Python ≥ 3.11 (developed on 3.14), managed with `uv`

**Primary Dependencies**: `mcp` (official Python SDK 2.x, `MCPServer`), `tree-sitter-language-pack`, `fastembed` (brings numpy and onnxruntime). Standard library for CLI (`argparse`), HTTP (`urllib`), BM25, diffs (`difflib`), hashing and JSON.

**Storage**: files only (pack folder, see [data-model.md](data-model.md)); data directory `%LOCALAPPDATA%\ragpack-data` or `~/.local/share/ragpack`

**Testing**: `pytest`, offline; scanners, embeddings and models mocked; sample repositories built in `tmp_path` by fixtures (no fake secrets committed)

**Target Platform**: Windows 10/11 first (feature 002 ships it); code stays cross-platform

**Project Type**: CLI + MCP server (library inside)

**Performance Goals**: deterministic scan within the profile budget (quick 1 min, standard 5 min, deep 20 min); query under 1 s for 10,000 chunks

**Constraints**: no run-time downloads; secrets redacted before any output; English output

**Scale/Scope**: up to 100,000 files (deep profile)

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle (v1.1.0) | How the plan meets it | Status |
|---|---|---|
| I. Spec First | spec clarified; plan, tasks follow | Pass |
| II. Local-First | assets bundled; scanners offline; own model opt-in and named in manifest; MCP results redacted | Pass |
| III. No Secrets | secret files excluded; lines redacted by gitleaks + built-in patterns; findings never carry values | Pass |
| IV. Reproducible | versioned pack format; citations verified by `write_doc`; inferred items marked | Pass |
| V. Simplicity | 3 runtime dependencies; stdlib BM25, HTTP, CLI, diff; functions ≤ 50 lines | Pass |
| VI. Agent-First | JSON frontmatter, JSONL chunks, JSON findings, `llms.txt` | Pass |
| Gates: English, offline tests, no personal paths, docs | tests mocked; manifest stores path hash only; README short + `docs/` pages per module | Pass |

Post-design re-check: Pass, no violations.

## Project Structure

### Documentation (this feature)

```text
specs/001-ragpack-core/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── cli.md
│   └── mcp-tools.md
└── tasks.md
```

### Source Code (repository root)

```text
pyproject.toml
README.md                 # short: what, install, first scan, connect MCP, link to docs/
docs/                     # architecture, pack-format, mcp-tools, scan-profiles, security,
                          # evaluation, write-back, development (+ desktop-app, installer in 002)
src/ragpack/
├── __main__.py           # python -m ragpack
├── cli.py                # argparse commands
├── mcp_server.py         # MCPServer tools, thin wrappers
├── paths.py              # data dir, assets dir, pack resolution
├── profiles.py           # PROFILES dict
├── ingest.py             # git ls-files, exclusions, limits, hashes
├── redact.py             # secret patterns, line redaction
├── security.py           # run scanners, normalize findings, security.md
├── codemap.py            # tree-sitter symbols, roles, modules, tree.md
├── pack.py               # manifest, scan orchestration, briefs, write_doc, citation check
├── index.py              # chunks, BM25, embeddings, hybrid query, llms.txt
├── evaluate.py           # eval_check, eval_record
├── writeback.py          # patch builder
└── llm.py                # optional own model: complete(), generate(), eval questions
tests/
├── conftest.py           # sample-repo fixture in tmp_path
└── test_<module>.py
scripts/
└── fetch_assets.py       # build-time download of scanners, model, parsers into assets/
```

**Structure Decision**: one package, one module per pipeline stage, no sub-packages; `assets/` is git-ignored and produced by `scripts/fetch_assets.py` for builds and the installer (feature 002).

## Complexity Tracking

No violations.
