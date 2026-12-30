# Pack format (version 1.7)

A pack is a folder, by default `<data dir>/packs/<repo>-<hash>/` (`%LOCALAPPDATA%\ragpack-data` on Windows, `~/.local/share/ragpack` elsewhere, `RAGPACK_HOME` overrides).

```text
manifest.json     revision, profile, writer, files (sha256), redactions, skipped checks/paths, documents, budget, incremental
codemap.json      modules (with depends_on) and files: language, role (source, test, config, docs, build, generated, data), lines, entry point, summary, symbols
                  (parsed: false when skipped), import_names, imports
findings.json     security findings (never secret values)
findings.sarif    the same findings as SARIF 2.1.0 (no snippets)
sbom.cdx.json     CycloneDX 1.5 SBOM from osv-scanner (absent when skipped)
steering.json     parsed, redacted ragpack.toml and its warnings (absent when there is neither)
docs/             overview, concepts, architecture, usage, ops, conventions, security, tree, modules/<name>, pages/<id>
chunks.jsonl      one retrievable chunk per line
code.jsonl        local only: the code itself in chunks, one line per file (never copied or written back)
vectors.npy       embeddings, row i = line i of chunks.jsonl; a zero row has no vector yet (absent without the model)
llms.txt          index of the docs, each with its first sentence; llms-full.txt: the written docs, without tree and security
eval/report.json  self-evaluation result
repo_path.json    local only: where the repository is (never written back)
```

## Documents

Markdown with frontmatter: one JSON object between `---` lines (JSON is valid YAML).

```text
---
{"id": "ops", "section": "ops", "title": "Run and operate", "citations": ["Makefile:4-5"], "inferred": false, "revision": "abc1234", "status": "written", "anchors": {"Makefile:4-5": "3f9a0c1d2b4e5f60"}, "tokens": 42}
---
# Run and operate

## Run
Run the project with `make run` [Makefile:4-5].
```

- Citation: `[path:start-end]` or `[path]`. `write_doc` rejects a citation to a file that was not scanned or to lines outside the file.
- Bracketed text is a citation candidate only when it contains `/` or ends with a file extension that starts with a letter; version-like text such as `[3.11]` or `[v1.0]` is not checked.
- A paragraph, list item or table data row with no citation is labeled `*(inferred)*`.
- `tokens`: tokens of the body (see [Tokens](#tokens)).
- `anchors`: `{citation: hash}`, a 16-character sha256 of each cited range of the redacted, whitespace-normalised file text; `null` for a whole-file citation. The manifest entry carries the same `anchors`, and `stale_citations` when the document is stale. See [freshness.md](freshness.md).
- `write_doc` also rejects a Mermaid block that cannot render and returns `diagram_warnings` and `support_warnings` ([freshness.md](freshness.md#checks-in-write_doc)).
- `writer`: who wrote the document, in the frontmatter and the manifest entry: `{"kind": "agent", "name": "claude-code", "model": "...", "tokens": {"input": n, "output": n}}` (`tokens` only when the agent reports them), `{"kind": "own-model", "provider": "...", "model": "..."}`, or `{"kind": "agent"}` for an agent connected through MCP. Absent in older packs.
- Text inside Mermaid blocks is never read as a citation.
- `pages/<id>`: extra documents asked for in `ragpack.toml` ([ragpack-toml.md](ragpack-toml.md)).
- Document status: `pending` → `written` → `stale` → `written`. On rescan, a document with `anchors` goes stale when the content of a cited range changed or its file was removed, or when a whole-file citation's file changed; a cited range whose content moved to other lines is re-anchored (new line numbers in the body, `citations` and `anchors`) and the document stays written. A document without `anchors` (written before format 1.3) goes stale when a file it cites changed. For `modules/<name>`, adding, removing or changing a file of the module also makes it stale. `ragpack check` reports the same against the working tree without rescanning ([freshness.md](freshness.md)).
- `manifest.json` and the repository list are written atomically (temporary file, then replace) under a `.lock` file, so parallel agents and rescans never lose a document.

## Chunks

`{"id": "ops#run", "doc": "ops", "section": "Run", "text": "...", "citations": ["Makefile:4-5"], "symbols": [], "language": "en", "status": "current", "tokens": 18}`. `status` is `stale` for chunks of a stale document; `language` is the manifest language for document chunks. Document sections are split at `##`; a heading without text gets no chunk; each scanned file also gets a chunk with its summary and symbols.

## Tokens

Token counts use the bundled embedding model's `tokenizer.json` (BAAI/bge-small-en-v1.5) when it is installed, else the estimate `ceil(characters / 4)`. `manifest.tokenizer` names the method (`BAAI/bge-small-en-v1.5` or `estimate-chars/4`). `llms.txt` shows each document's count and the total of `llms-full.txt`. Counts differ between models; use them as a budget guide.

## Roles

`files[].role` comes from the path and, for data, the size:

- `generated`: lock files, minified files, source maps and `*.generated.*`. `data`: CSV, TSV and JSONL files, JSON and XML files over 50 KB, and SQL files of which at least 60% of the lines insert rows. Both stay in the code map and the tree, but a writing model gets only their names, not their content.
- A YAML file in `.github/workflows` is `config`.
- `entry_point` is true for a usual entry file name, or a Python file with a line that starts with `if __name__ == "__main__"`.
- `modules[].has_tests` is true when the module holds a test file, or a test file elsewhere imports one of its files.

## Modules

A module is a top-level folder, or the folder below `src`, `lib`, `packages` and `apps`. One with more than 200 files and at least two subfolders is split into its subfolders, at most three times; files beside the subfolders stay in the module of the folder. `modules[].name` holds the result, and a file belongs to the deepest module folder that contains it.

## Import graph

- `files[].import_names`: module names the file imports, as written (Python dotted names, with leading dots for relative imports; `from a import b` gives `a` and `a.b`; JavaScript/TypeScript and Go quoted specifiers). Taken from the same tree-sitter parse as the symbols, so files without an installed parser have none.
- `files[].imports`: the repository files those names resolve to, sorted, without the file itself. Best effort: Python relative imports, absolute names from the importer's ancestor folders then `src/` and `lib/` (`name.py` or `name/__init__.py`); JavaScript/TypeScript relative specifiers with the usual extensions and `index` files; Go packages by folder (every non-test `.go` file of the deepest folder that ends the import path). SQL files have the tables, procedures, views, functions and triggers they define as symbols and the names they use as `import_names`: a name leads to the file that defines it, first by schema and database, then by the nearest folder. Unresolved names (standard library, registry packages) are ignored. Imports are resolved again on every scan, also for reused entries, so a newly added file becomes a target without re-parsing its importers.
- `files[].inferred_imports`: those of `imports` whose target was a guess between equal names (SQL). Absent when there are none.
- `modules[].depends_on`: the other modules this module's files import.
- `docs/tree.md` ends with `## Module dependencies` (a Mermaid `graph LR`) and `## Most imported files` (up to 10, ordered by PageRank over the import graph). Both are deterministic.

## Incremental rescans

- `manifest.incremental` counts the work of the last scan: `files_parsed`, `files_reused` (code-map entries kept because the file's sha256 did not change), `chunks_embedded` and `chunks_reused` (vectors kept because the chunk text's sha256 did not change).
- Reuse needs a previous pack of the same format and ragpack version; any other pack is rescanned in full. Delete the pack folder to force a full scan. A change of the redaction rules raises the format, so the new rules reach unchanged files too.
- A code-map file with `parsed: false` had its symbols skipped because the time budget ran out; the next scan parses it.

## Versions

- **1.7**: large folders split into modules, SQL symbols and references, `inferred_imports`, UTF-16 files with a byte order mark, addresses and phone numbers masked, `code.jsonl`, the documents `concepts` and `conventions` ([concepts.md](concepts.md)), pending in an older pack after its next scan (feature 015). Older packs still load; a chat finds their documents and file cards, but no code until the next scan.
- **1.6**: roles `generated` and `data`, `has_tests` also from tests elsewhere, `osv_key` in the manifest (what the last osv-scanner result depends on), `embedding_model` names the INT8 copy of the model, `steering.json` only when needed, one sentence per document in `llms.txt`, `llms-full.txt` without `tree` and `security`, no heading-only chunks (feature 014); `tokens` in the `writer` of a document (feature 013). Older packs still load and are rescanned in full; until then their vectors, made by another copy of the model, are not used and search is by keyword.
- **1.3**: code-map `import_names` and `imports` on files, `depends_on` on modules, dependency sections in `tree.md` (feature 008); `anchors` in document frontmatter and manifest entries, `stale_citations` in manifest entries, per-range staleness and re-anchoring on rescan (feature 007). 1.0 to 1.2 packs still load (a file without `imports` has no edges) and are rescanned in full; their documents keep file-level staleness until rewritten.
- **1.5**: new redaction rules ([security.md](security.md#values-that-cannot-be-secrets)); `test_file` on findings in test files, with severity `low` for the general rules; every package in `sbom.cdx.json` (feature 010). Older packs still load, keep their findings until the next scan and are then rescanned in full; their documents stay fresh ([freshness.md](freshness.md#packs-from-an-older-format)).
- **1.4**: `writer` on each document (feature 009).
- **1.2**: `tokens` on documents and chunks, `manifest.tokenizer`, `manifest.language` from `ragpack.toml`, `findings.sarif`, `sbom.cdx.json`, `steering.json`, `pages/<id>` documents, `sbom` in `skipped_checks`, token counts in `llms.txt` (feature 005); `manifest.incremental`, code-map `parsed: false`, `embedding_model` carried over by a scan that skips the index stage (feature 004). 1.0 and 1.1 packs still load and are rescanned in full; a document or chunk without `tokens` is counted when needed.
- **1.1**: chunk `status`, finding `end_line`, citation candidates, table-row labels, atomic locked writes. 1.0 packs still load: a chunk without `status` is `current`, a finding without `end_line` covers one line.
- **1.0**: first format.

Full field list: [specs/001-ragpack-core/data-model.md](../specs/001-ragpack-core/data-model.md).
