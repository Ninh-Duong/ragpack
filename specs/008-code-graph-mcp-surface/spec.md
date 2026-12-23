# Feature Specification: Code graph and a clearer MCP surface

**Feature Branch**: `008-code-graph-mcp-surface`

**Created**: 2026-12-23

**Status**: Implemented

**Input**: User description: "Give agents a map of how the code connects and a smaller, clearer MCP surface: a file-level import graph from the tree-sitter parse (tslp exposes imports in its process result — check the installed tree_sitter_language_pack 2.x API) with a PageRank repo map used to pick context files for the own model instead of alphabetical order; a deterministic module-dependency Mermaid diagram in the tree/architecture material; an impact tool that, for a git diff (working tree vs HEAD, or a given base revision), lists changed files, the modules and documents they affect and the files that import them; and an MCP surface with get_doc(pack, doc_id) (replacing get_tree, keeping get_tree as an alias for one release or dropping it — decide and record), MCP resources for pack documents (llms.txt and docs/*), and a 'write-pending-docs' prompt that guides an agent through scan → write_doc → build_index."

## Executive Summary

A pack tells an agent which files and symbols exist, but not how files depend on each other. An agent asked to change a function cannot see who imports its file, and ragpack's own model picks context files in alphabetical order, so the files that matter most (the ones everything imports) can fall outside its context window. The MCP surface has one tool per fixed document (`get_tree`) and nothing for the others, no MCP resources and no prompt that shows a new agent the workflow. This feature adds a file-level import graph to the code map, ranks files with PageRank, draws module dependencies in the tree document, adds an `impact` tool for git changes, and gives the MCP server `get_doc`, resources and a guiding prompt.

## Clarifications

### Session 2026-12-23 (autonomous)

The user asked for an autonomous run without confirmations; each question was answered with the recommended option.

- Q: Where do imports come from? → A: From the same tree-sitter `process` call that yields symbols (tree-sitter-language-pack 2.2: `ProcessResult.imports[].source` is the import statement text). No second parse; files without an installed parser have no imports, like symbols.
- Q: What is stored per file? → A: `import_names` (module names as written: dotted names for Python, quoted paths for JavaScript/TypeScript and Go) and `imports` (resolved repository paths). Names are stored so a reused entry of an unchanged file is resolved again against the current file set (a newly added file can become an import target without re-parsing the importer).
- Q: How are names resolved? → A: Best effort per language. Python: relative imports from the importer's package; absolute names from each ancestor folder of the importer (nearest first), then `src/` and `lib/`, as `name.py` or `name/__init__.py`; `from a import b` yields both `a` and `a.b`. JavaScript/TypeScript: only relative specifiers, with the usual extensions and `index` files (`.js` also tries `.ts`/`.tsx`). Go: every non-test `.go` file of the deepest folder whose path ends the import path. Unresolved names are ignored.
- Q: Which way does PageRank flow? → A: From an importer to the files it imports (damping 0.85, power iteration to an L1 change below 1e-12 or 100 iterations, dangling rank spread evenly). Ties, and packs without a graph, fall back to path order, so the result is deterministic.
- Q: Where is the repo map used? → A: The own model's context selection (`llm._relevant_files`): README and entry points first, then files by rank, then path. The tree document lists the ten most imported files. Agent briefs are unchanged (out of scope; `pack.py` is shared with a parallel feature).
- Q: Where does the module-dependency diagram go? → A: In the `tree` document (fixed, deterministic, regenerated each scan), as a `## Module dependencies` Mermaid `graph LR`; modules gain `depends_on`. The agent-written `architecture` document can copy it; its brief is unchanged.
- Q: What does impact compare? → A: `git diff --name-only <base> --` (default `HEAD`) plus untracked, not ignored files, run in the pack's repository (`repo_root(pack)`). The base must look like a revision (no leading `-`, no spaces or shell characters). Output: `base`, `changed` paths, `modules`, `documents` (module documents of changed files, documents citing a changed file, and `tree`), and `importers` (files of the code map that import a changed file, excluding changed files). No file content.
- Q: Keep or drop `get_tree`? → A: Keep it for one release as a deprecated alias of `get_doc(pack, "tree")` (its description says so); remove it in the release after. Existing agents and documentation keep working.
- Q: Which resources? → A: `ragpack://packs` (pack list with folder names), `ragpack://packs/{pack}/llms.txt` and `ragpack://packs/{pack}/docs/{+doc_id}`. `{pack}` is a pack folder name in the data directory (never a path); the document id must be listed in the manifest. Text is secret-redacted like tool results.
- Q: Is a pack format change needed? → A: Yes, additive: format `1.3` adds `import_names` and `imports` on code-map files and `depends_on` on modules. Older packs load (readers default to no edges and previous ordering) and rescan in full, which fills the new fields.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - An agent sees how the code connects (Priority: P1)

An agent reads the tree document of a scanned repository and sees which modules depend on which (a Mermaid diagram) and which files are imported most. In the code map, each file lists the repository files it imports.

**Why this priority**: Dependencies are the first thing an agent needs before changing or documenting code; everything else in this feature builds on the graph.

**Independent Test**: Scan a fixture repository where a test imports a source module; `codemap.json` lists the import, the module lists its dependency, the tree document has the diagram and the most imported file; two renders of the same code map are identical.

**Acceptance Scenarios**:

1. **Given** a Python repository, **When** it is scanned, **Then** each file entry has `imports` with the repository files it imports and each module has `depends_on`.
2. **Given** a scanned repository, **When** the tree document is read, **Then** it contains a `## Module dependencies` Mermaid graph and a `## Most imported files` list, identical across scans of the same files.
3. **Given** an unchanged file whose import target is added later, **When** the repository is rescanned, **Then** the file is not re-parsed and its `imports` include the new file.
4. **Given** relative JavaScript/TypeScript imports or Go package imports, **When** they are resolved, **Then** they map to repository files; registry packages and the standard library are ignored.

---

### User Story 2 - The own model reads the most important files first (Priority: P2)

With an own model configured, ragpack picks context files for each document by import rank instead of alphabetical order, so files that much of the code depends on are included before the context limit.

**Why this priority**: Better context directly improves generated documents, at no extra cost.

**Independent Test**: For a code map where two files import a third, the third comes first among source files; a code map without imports keeps path order.

**Acceptance Scenarios**:

1. **Given** a code map with imports, **When** context files are chosen, **Then** README and entry points come first, then files by PageRank, then by path.
2. **Given** a pack of format 1.2 (no imports), **When** context files are chosen, **Then** the order is the previous path order.

---

### User Story 3 - An agent checks the impact of a change (Priority: P2)

Before or after editing, an agent calls `impact(pack)` (or `ragpack impact <pack> --base <rev>`) and gets the changed files, their modules, the pack documents that will need a look and the files that import the changed ones.

**Why this priority**: Agents editing code need to know what else to read and test; this answer is cheap to compute from git and the graph.

**Independent Test**: In a scanned temporary repository, change a source file and add an untracked file; `impact` lists both, their modules, `tree` and the module document, and the test file that imports the changed file. With a base revision, committed changes are listed. Bad revisions are refused.

**Acceptance Scenarios**:

1. **Given** working-tree changes, **When** `impact(pack)` runs, **Then** it returns changed paths, modules, documents and importers, without file content.
2. **Given** a base revision, **When** `impact(pack, base)` runs, **Then** changes since that revision are listed.
3. **Given** a base that is not a revision (an option, spaces, shell characters, an unknown name), **When** `impact` runs, **Then** it fails with a one-line error and runs nothing else.

---

### User Story 4 - A smaller, clearer MCP surface (Priority: P3)

An agent reads any pack document with one tool, `get_doc(pack, doc_id)`, or as an MCP resource, and a new agent can start from the `write-pending-docs` prompt, which walks through scan → read → write_doc → build_index.

**Why this priority**: Discoverability; it changes no pack content.

**Independent Test**: `get_doc(pack, "tree")` equals `get_tree(pack)`; unknown and pending documents give clear errors; resources return redacted text for documents (including ids with `/`) and `llms.txt`; invalid pack names and traversal are refused; the prompt lists the steps in order.

**Acceptance Scenarios**:

1. **Given** a pack, **When** `get_doc(pack, doc_id)` is called for a written document, **Then** its Markdown body is returned, secret-redacted.
2. **Given** an id not in the manifest (for example `../manifest`), **When** `get_doc` is called, **Then** it fails and lists the valid ids.
3. **Given** an MCP client, **When** it lists resources and prompts, **Then** it sees the pack list, the `llms.txt` and document templates, and `write-pending-docs`.
4. **Given** an agent using `get_tree`, **When** it calls it, **Then** it still works and its description marks it deprecated.

### Edge Cases

- A file imports itself (for example `from . import x` inside `x/__init__.py`): the self edge is dropped.
- Circular imports: PageRank converges; no special handling.
- No resolvable imports: the tree says "No imports between modules were resolved." and has no most-imported list.
- A language without an installed parser: no imports, like symbols.
- A deleted file in the diff: listed as changed; its importers still come from the code map.
- A repository without commits: `impact` with the default base fails with git's one-line reason.
- A pending document read through `get_doc` or a resource: a clear "pending" error.
- Module names with characters Mermaid does not accept as ids: node ids are `m<index>`, names are labels.

## Requirements *(mandatory)*

### Functional Requirements

Import graph (US1)

- **FR-001**: The code-map entry of a parsed file MUST carry `import_names` taken from the same parse that yields its symbols.
- **FR-002**: Building the code map MUST resolve `import_names` to repository paths per language (Python, JavaScript/TypeScript, Go) and store them sorted as `imports`, without the file itself; unresolved names are ignored.
- **FR-003**: Each module MUST carry `depends_on`: the sorted names of other modules its files import.
- **FR-004**: A reused code-map entry MUST keep its `import_names` and MUST be resolved again against the current files.
- **FR-005**: The tree document MUST include a deterministic Mermaid module-dependency graph and up to ten most imported files ordered by PageRank.

Repo map (US2)

- **FR-006**: ragpack MUST compute PageRank over the import graph with the standard library, deterministically (ties by path).
- **FR-007**: The own model's context selection MUST order candidate files by README, entry point, then PageRank, then path; without a graph the order MUST equal the previous path order.

Impact (US3)

- **FR-008**: `impact(pack, base=None)` MUST list paths changed against `base` (default `HEAD`) plus untracked, not ignored files, from the pack's repository.
- **FR-009**: `impact` MUST return the modules of the changed paths, the documents they affect (module documents, documents citing a changed path, `tree`) and the code-map files that import a changed path (not themselves changed); it MUST NOT return file content.
- **FR-010**: `impact` MUST refuse a base that starts with `-` or contains characters outside a revision's syntax, and MUST report git failures in one line.
- **FR-011**: The CLI MUST offer `ragpack impact <pack> [--base REV] [--json]`; the MCP server MUST offer an `impact` tool.

MCP surface (US4)

- **FR-012**: The MCP server MUST offer `get_doc(pack, doc_id)` for any document listed in the manifest and MUST refuse other ids.
- **FR-013**: `get_tree` MUST remain for one release as a deprecated alias of `get_doc(pack, "tree")`.
- **FR-014**: The MCP server MUST offer resources for the pack list, each pack's `llms.txt` and each pack document, addressed by pack folder name; resource text MUST be secret-redacted.
- **FR-015**: The MCP server MUST offer a `write-pending-docs` prompt (arguments `repo`, `profile`) that guides an agent through scan, reading, `write_doc` with citations and `build_index`.
- **FR-016**: The pack format MUST become `1.3`, documented in `docs/pack-format.md`; older packs MUST still load.

### Key Entities

- **Code-map file entry**: gains `import_names` (list of strings) and `imports` (list of repository paths).
- **Module**: gains `depends_on` (list of module names).
- **Impact result**: `{base, changed, modules, documents, importers}`; computed on request, never stored.

## Non-Functional Requirements

- **NFR-001 (Simplicity)**: No new dependency; PageRank and resolution in the standard library (Constitution V). Functions ≤ 50 lines.
- **NFR-002 (Security)**: Every new MCP result and resource passes `redact_value`; `impact` passes arguments to git as a list after validation, never through a shell (Constitution II, III).
- **NFR-003 (Determinism)**: The same files produce the same `imports`, `depends_on`, ranking and tree text (Constitution IV).
- **NFR-004 (Performance)**: Resolution and PageRank add under one second on a 3,000-file code map.
- **NFR-005 (Compatibility)**: Public names and result shapes keep working (`get_tree`, `get_codemap`, `pack.scan`, `codemap.symbols`, `codemap.render_tree`).

## Non-Goals

- Symbol-level call graphs or cross-file reference resolution.
- Resolving imports through build configuration (Python path settings, TypeScript `paths`, `go.mod` replace directives, package workspaces).
- Changing agent briefs or the `architecture` brief.
- Transitive impact (importers of importers) and test selection.
- Removing `get_tree` in this release.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the fixture repository, the test file's import of the source module is in `codemap.json` and in the tree diagram.
- **SC-002**: On ragpack's own source tree, most internal imports resolve (recorded in research.md).
- **SC-003**: Resolution plus PageRank on a synthetic 3,000-file code map takes under one second (recorded in research.md).
- **SC-004**: The MCP server lists `get_doc`, `impact`, 3 resource entries (1 resource, 2 templates) and 1 prompt.

## Acceptance Criteria

- [x] AC-1: File entries carry `import_names` and resolved `imports`; modules carry `depends_on` (FR-001..FR-003).
- [x] AC-2: Reused entries are re-resolved; a new target file is picked up without re-parsing the importer (FR-004).
- [x] AC-3: The tree document has a deterministic module diagram and the most imported files (FR-005).
- [x] AC-4: PageRank is deterministic and stdlib-only; own-model context follows it and falls back to path order (FR-006, FR-007).
- [x] AC-5: `impact` lists changed files, modules, documents and importers for the working tree and a base revision; bad bases are refused (FR-008..FR-011).
- [x] AC-6: `get_doc` serves listed documents and refuses others; `get_tree` is a deprecated alias (FR-012, FR-013).
- [x] AC-7: Resources and the prompt are listed and return redacted text (FR-014, FR-015).
- [x] AC-8: New packs report format `1.3`; older packs load and rescan in full (FR-016).

## Assumptions

- The Python tree-sitter parser is installed in the default parser cache for the tests that scan; JavaScript/TypeScript and Go resolution is tested on code-map entries directly because their parsers are not installed on the development machine.
- MCP clients that support resource templates can read documents whose id contains `/` through the reserved-expansion template `{+doc_id}`.
