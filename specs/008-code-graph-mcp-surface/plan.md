# Implementation Plan: Code graph and a clearer MCP surface

**Branch**: `008-code-graph-mcp-surface` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/008-code-graph-mcp-surface/spec.md`

## Summary

Take import statements from the tree-sitter `process` result that already yields symbols, store them per file as `import_names`, and resolve them to repository paths (`imports`) when the code map is assembled, so reused entries are resolved against the current files. A new `graph.py` holds name extraction, per-language resolution, PageRank (stdlib power iteration) and the Mermaid module-dependency rendering appended to the tree document. `llm._relevant_files` orders context files by rank. A new `impact.py` combines `git diff --name-only` with the graph; the CLI gets an `impact` subcommand and the MCP server an `impact` tool. The MCP server gains `get_doc` (with `get_tree` as a deprecated alias), three resource entries and a `write-pending-docs` prompt. Pack format 1.2 → 1.3 (additive). No new dependency.

## Technical Context

**Language/Version**: Python ≥ 3.11

**Primary Dependencies**: unchanged (mcp 2.3 `MCPServer.resource` / `MCPServer.prompt`, tree-sitter-language-pack 2.2 `ProcessResult.imports`); stdlib `posixpath`, `re`, `subprocess`

**Storage**: `codemap.json` (new fields); impact results are not stored

**Testing**: pytest, offline; temporary git repositories built in tests; git failure faked with a monkeypatched `subprocess.run`

**Target Platform**: Windows 10+ and Linux

**Project Type**: library + CLI + MCP server

**Performance Goals**: resolution + PageRank + tree rendering < 1 s on 3,000 files

**Constraints**: no new dependency; functions ≤ 50 lines; `pack.py` edits minimal (a parallel feature edits citations and `write_doc`): only the format constant; `redact.py` untouched; `cli.py` additive; public names and result shapes kept

**Scale/Scope**: 2 new modules (`graph.py`, `impact.py`), edits to `codemap.py`, `llm.py`, `mcp_server.py`, `cli.py`, `pack.py` (one line); 6 docs pages

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.* Constitution v1.1.0.

| Principle | Check | Result |
|---|---|---|
| I. Spec First | `specs/008-code-graph-mcp-surface/` with spec, clarifications, plan, tasks | Pass |
| II. Local-first | Graph from the bundled parser; `impact` runs the local git only; nothing downloaded; resources serve local pack files | Pass |
| III. No secrets in packs | `import_names` come from parsed import statements (module names, not values); every new MCP result and resource passes `redact_value`; `impact` returns paths and ids, never content | Pass |
| IV. Standard, reproducible output | Sorted imports, sorted `depends_on`, deterministic PageRank with path tie-break, identical tree text for identical files (tested); format 1.3 documented | Pass |
| V. Simplicity | Stdlib power iteration (no networkx); best-effort resolution without build-config parsing; one new module per concern | Pass |
| VI. Agent-first | Dependencies in JSON (`imports`, `depends_on`) and in the tree document; one `get_doc` tool for every document; resources and a guiding prompt for discovery | Pass |
| Quality gates | English, offline tests for success and failure paths, docs updated in the same change, no local paths | Pass |

Re-check after design: Pass (Complexity Tracking empty).

## System Architecture & Data Flow

```mermaid
graph LR
  file[file pass: one read] --> parse[codemap.parse_source<br/>one tree-sitter process]
  parse --> sym[symbols]
  parse --> names[import_names]
  old[(previous codemap entry<br/>sha256 unchanged)] --> asm
  sym --> asm[codemap.assemble]
  names --> asm
  asm --> res[graph.resolve<br/>Python / JS-TS / Go]
  res --> cm[(codemap.json 1.3<br/>imports, depends_on)]
  cm --> pr[graph.pagerank]
  pr --> tree[tree.md: module diagram,<br/>most imported files]
  pr --> llm[llm._relevant_files]
  git[git diff --name-only base<br/>+ untracked] --> imp[impact.impact]
  cm --> imp
  man[(manifest documents)] --> imp
  imp --> out[CLI impact / MCP impact]
  docs[(docs/*.md, llms.txt)] --> mcp[get_doc, resources]
  mcp --> red[_out: redact_value]
```

### Design decisions

1. **One parse (`codemap.py`)**: `parse_source(text, language) -> (symbols, import_names)` replaces the body of `symbols()`, which stays as a wrapper. `entry_from_text` calls `parse_source` once and adds `import_names` (empty when not parsed).
2. **Names (`graph.import_names`)**: Python statements are normalised (comments, parentheses, whitespace) and split: `import a.b as c, d` → `a.b`, `d`; `from .x import y, z` → `.x`, `.x.y`, `.x.z` (`*` skipped). Other languages: every quoted string in the statement (covers grouped Go imports).
3. **Resolution (`graph.resolve`, called from `codemap.assemble`)**: Python: candidates `root/name.py` and `root/name/__init__.py`; relative names use the importer's package (one folder up per extra dot), absolute names try every ancestor folder of the importer, nearest first, then `src/`, `lib/`; the first existing candidate wins. JS/TS: relative specifiers only, normalised against the importer folder, suffixes `""`, `.ts`, `.tsx`, `.js`, `.jsx`, `.mjs`, `.cjs` and `index.*`; `.js` also tries `.ts`/`.tsx`. Go: every non-test `.go` file of the deepest folder `d` with `import_path.endswith("/" + d)`. Results are sorted and the file itself removed. Because resolution runs in `assemble`, a reused entry (feature 004) is re-resolved against the current files with no change to `pack._FilePass`.
4. **Modules**: `depends_on` = sorted modules of a module's imports, minus itself.
5. **PageRank (`graph.pagerank`)**: nodes sorted; rank flows importer → imported; damping 0.85; dangling rank spread evenly; stop at L1 change < 1e-12 or 100 iterations. `ranked(cmap)` sorts by `(-round(rank, 12), path)`. A pack without `imports` has no edges: every rank equal, path order.
6. **Tree (`graph.render_dependencies`)**: appended to `render_tree`: `## Module dependencies` with `graph LR` arrows `m<i>["name"] --> m<j>["dep"]` in module order (or a one-line note when none), then `## Most imported files`: up to 10 files that have importers, by rank, each `- \`path\`: imported by N files [path]` (a valid citation).
7. **Own model (`llm._relevant_files`)**: sort key `(not README, not entry point, rank index)`; module documents sort their files by rank index.
8. **Impact (`impact.py`)**: `changed_files(repo, base)` validates `base` against `^[\w./@^~{}:+-]+$` and no leading `-`, runs `git diff --name-only -z <base> --` and `git ls-files -o --exclude-standard -z` with a list argv (no shell), and raises `ValueError("git diff failed: <first stderr line>")`. `impact(pack, base)` adds modules (`module_of`), documents (manifest ids that are module documents of changed modules, cite a changed path, or `tree` when anything changed) and importers (`graph.importers`, minus changed files).
9. **MCP (`mcp_server.py`)**: `_doc_text(pack, doc_id)` checks the id against the manifest (so `../x` is refused) and that the file exists (else "pending"). Tools: `get_doc`, `get_tree` (deprecated alias), `impact`. Resources: `ragpack://packs` (registry list plus folder `name`), `ragpack://packs/{pack}/llms.txt`, `ragpack://packs/{pack}/docs/{+doc_id}`; `_named_pack` accepts only a folder name (no separators, no leading dot) under `data_dir()/packs`; the SDK's `ResourceSecurity` also rejects traversal and absolute values. Prompt `write-pending-docs(repo, profile="standard")` returns the workflow text. All results go through `_out`.
10. **CLI (`cli.py`)**: additive `impact <pack> [--base REV]` with text and `--json` output; errors are `ValueError` → exit 1.
11. **Format 1.3 (`pack.py`)**: only `PACK_FORMAT_VERSION`. A 1.2 pack is not reused by the incremental scan (format differs), so its rescan parses every file and fills the new fields.

## Data Models & Interface Contracts

See [data-model.md](data-model.md) and [contracts/](contracts/). Summary:

- Code-map file entry: `+ import_names: [str]`, `+ imports: [path]`; module: `+ depends_on: [name]`; `pack_format_version: "1.3"`
- MCP: `+ get_doc(pack, doc_id)`, `+ impact(pack, base=None)`, `get_tree` deprecated; resources and prompt as above
- CLI: `+ ragpack impact <pack> [--base REV] [--json]`
- Python: `codemap.parse_source`, `graph.{import_names, resolve, pagerank, ranked, importers, edges, render_dependencies}`, `impact.{changed_files, impact}`

## Project Structure

### Documentation (this feature)

```text
specs/008-code-graph-mcp-surface/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/mcp-tools.md
├── contracts/cli.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
src/ragpack/
├── graph.py       # new: import names, resolution, PageRank, module diagram
├── impact.py      # new: git changes → modules, documents, importers
├── codemap.py     # parse_source, import_names on entries, depends_on, tree sections
├── llm.py         # context files by rank
├── mcp_server.py  # get_doc, get_tree alias, impact, resources, prompt
├── cli.py         # impact subcommand (additive)
└── pack.py        # format 1.3 (one line)
tests/test_graph.py (new), tests/test_incremental.py (patch target), tests/test_consistency.py (format)
docs/{pack-format,mcp-tools,architecture,retrieval}.md, specs/001-ragpack-core/contracts/{mcp-tools,cli}.md
```

**Structure Decision**: single project; the graph gets its own module because codemap, llm and impact all read it.

## Phased Implementation Strategy

1. **Setup**: read the installed tslp and mcp APIs (research R1, R2); baseline tests.
2. **US1** (P1): names, resolution, `depends_on`, tree sections, format 1.3, reuse re-resolution.
3. **US2** (P2): PageRank, `ranked`, own-model ordering.
4. **US3** (P2): `impact.py`, CLI subcommand, MCP tool.
5. **US4** (P3): `get_doc`, alias, resources, prompt, instructions.
6. **Polish**: docs, measurements, function-length check, convergence.

## Risks & Mitigation

| Risk | Mitigation |
|---|---|
| Ambiguous Python names resolve to the wrong file (for example a top-level `utils.py` shadowing a package module) | Nearest-ancestor first mirrors how scripts and tests import; documented as best effort |
| Another feature also bumps the format to 1.3 | The pack-format entry lists this feature's fields in their own bullet so the two merge into one 1.3 entry |
| Resource ids with `/` (module documents) | `{+doc_id}` reserved expansion; tested with `modules/src-app` |
| `base` used for option injection | Regex and leading-dash check, argv list, `--` before paths |
| Tests that slowed `codemap.symbols` to exceed the budget | They now patch `codemap.parse_source`, the function the scan calls |

## Complexity Tracking

None.
