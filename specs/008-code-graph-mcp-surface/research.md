# Research: feature 008

## R1 tree-sitter-language-pack imports

- Installed: tree-sitter-language-pack 2.2.0, Python parser in the default cache. `pack.process(text, ProcessConfig(language=...))` returns a `ProcessResult` with `structure`, `symbols`, `imports`, `exports`, `comments`, `docstrings`, `metrics`, `chunks`, `diagnostics`.
- `imports[i]` has `source`, `items`, `alias`, `is_wildcard`, `span`. For Python, `source` is the whole statement text (`from ..x.y import z as w`), `items` the imported names (`["z"]`), `alias` the alias (`"w"`). `import p.q as r` gives `items == ["p.q"]`.
- Decision: parse `source` (always present, same shape across languages) rather than `items`, because `items` loses the `from` module and relative dots; for quoted-path languages the specifier is the quoted string in `source`.
- Imports come from the same `process` call as symbols: no extra parse cost.

## R2 mcp 2.3 resources and prompts

- `MCPServer.resource(uri, *, name, title, description, mime_type, ..., security)` registers a static resource, or a template when the URI has `{params}` matching the function's parameters. Templates follow RFC 6570; `{+var}` keeps reserved characters, so `docs/{+doc_id}` matches `docs/modules/src-app`.
- Template parameters pass `ResourceSecurity` (default: reject `..` components, absolute paths, NUL) before the function runs; a failure raises `ResourceSecurityError`.
- `MCPServer.prompt(name, title, description)`; a function returning `str` becomes one user message. `list_prompts`, `get_prompt`, `list_resources`, `list_resource_templates`, `read_resource` are callable in-process (used by the tests).

## R3 Resolution on ragpack's own sources (SC-002)

Method: code-map entries for every tracked `.py` file under `src/` and `tests/` of this repository (42 files at measurement time), assembled with `codemap.assemble`.

- 182 resolved edges. Of 180 `ragpack` / `ragpack.<module>` references, 176 resolved; the 4 unresolved pointed at `ragpack.graph` and `ragpack.impact`, which were not yet tracked when measured (the file list came from `git ls-files`). Every reference to a tracked module resolved.
- Module dependencies: `tests → src/ragpack`. Highest ranks: `src/ragpack/paths.py`, `src/ragpack/__init__.py`, `src/ragpack/pack.py`, `src/ragpack/redact.py`, `src/ragpack/index.py`.

## R4 Cost on 3,000 files (SC-003)

Synthetic code map: 3,040 Python entries in 40 packages, four import names each (cross-package module, own package, `os`, relative sibling), 9,000 resolved edges. Windows 11 laptop, Python 3.12.

| Step | Time |
|---|---|
| `codemap.assemble` (resolution + modules) | 0.10 s |
| `graph.ranked` (PageRank) | 0.05 s |
| `codemap.render_tree` (tree + dependency sections, includes a second PageRank) | 0.06 s |

Total well under the 1 s target.

## R5 Alternatives considered

- **networkx PageRank**: rejected (new dependency; Constitution V). The power iteration is 20 lines.
- **Storing only resolved paths**: rejected; a reused entry could not pick up a newly added target without re-parsing. Storing names costs a few bytes per import.
- **Resolving through `pyproject.toml`, `tsconfig.json` `paths` or `go.mod`**: deferred (non-goal); ancestor folders plus `src/`/`lib/` cover common layouts, and Go suffix matching needs no module path.
- **Dropping `get_tree` now**: rejected; agents and saved prompts call it. One release as an alias, then removal.
- **A diagram in the `architecture` document**: that document is written by the agent or model; the deterministic diagram goes in `tree`, which the architecture brief already sends agents to via the code map.
