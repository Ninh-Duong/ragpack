# Quickstart validation: ragpack core

Proves the feature end to end on a sample repository. Data shapes: [data-model.md](data-model.md); commands: [contracts/cli.md](contracts/cli.md); tools: [contracts/mcp-tools.md](contracts/mcp-tools.md).

## Prerequisites

- Python ≥ 3.11, `uv`, `git`.
- Optional assets in `assets/` (or `RAGPACK_ASSETS`): scanners, embedding model, parsers. Without them the scan still runs and lists the skipped checks.

## Setup

```sh
uv sync
uv run pytest            # offline unit tests, model and network mocked
```

## Scenario 1: deterministic scan (US1, US2)

```sh
uv run ragpack scan path/to/sample-repo --profile quick
uv run ragpack list
```

Expect: a pack with `manifest.json`, `codemap.json`, `findings.json`, `docs/tree.md`, `docs/security.md`; `overview`, `architecture`, `usage`, `ops` and module docs `pending`; missing scanners listed in `skipped_checks`.

## Scenario 2: secrets never leak (SC-003)

Create a sample repository with a fake key in `config.py` and a `.env` file, scan it, then search the pack:

```sh
uv run ragpack scan sample --profile quick
grep -r "<fake key>" <pack>   # no match
```

Expect: `.env` absent; the line in `config.py` shows `[REDACTED:...]`; a finding with path and line.

## Scenario 3: agent writes the docs (US1, FR-008)

Register `uv run ragpack mcp` in an MCP client, then ask the agent: "Use ragpack to scan this repository and write all pending documents." Expect every document `written`, citations verified, `inferred` items marked.

## Scenario 4: retrieval (US3)

```sh
uv run ragpack index <pack>
uv run ragpack query <pack> "how do I run this project?"
```

Expect: the ops chunk among the top results with citations to the run files.

## Scenario 5: write-back (US5)

```sh
uv run ragpack writeback <pack> sample
git -C sample apply --check ../ragpack-ai-context.patch
git -C sample status --short   # unchanged
```

Expect: every path in the patch under `ragpack/.ai-context/`; the repository untouched.
