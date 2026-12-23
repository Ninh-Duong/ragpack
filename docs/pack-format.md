# Pack format (version 1.1)

A pack is a folder, by default `<data dir>/packs/<repo>-<hash>/` (`%LOCALAPPDATA%\ragpack-data` on Windows, `~/.local/share/ragpack` elsewhere, `RAGPACK_HOME` overrides).

```text
manifest.json     revision, profile, writer, files (sha256), redactions, skipped checks/paths, documents, budget
codemap.json      modules and files: language, role, lines, entry point, summary, symbols
findings.json     security findings (never secret values)
docs/             overview, architecture, usage, ops, security, tree, modules/<name>
chunks.jsonl      one retrievable chunk per line
vectors.npy       embeddings, row i = line i of chunks.jsonl (absent without the model)
llms.txt          index of the docs; llms-full.txt: all docs concatenated
eval/report.json  self-evaluation result
repo_path.json    local only: where the repository is (never written back)
```

## Documents

Markdown with frontmatter: one JSON object between `---` lines (JSON is valid YAML).

```text
---
{"id": "ops", "section": "ops", "title": "Run and operate", "citations": ["Makefile:4-5"], "inferred": false, "revision": "abc1234", "status": "written"}
---
# Run and operate

## Run
Run the project with `make run` [Makefile:4-5].
```

- Citation: `[path:start-end]` or `[path]`. `write_doc` rejects a citation to a file that was not scanned or to lines outside the file.
- Bracketed text is a citation candidate only when it contains `/` or ends with a file extension that starts with a letter; version-like text such as `[3.11]` or `[v1.0]` is not checked.
- A paragraph, list item or table data row with no citation is labeled `*(inferred)*`.
- Document status: `pending` → `written` → `stale` → `written`. A document goes stale on rescan when a file it cites, or for `modules/<name>` a file of that module, was changed, added or removed.
- `manifest.json` and the repository list are written atomically (temporary file, then replace) under a `.lock` file, so parallel agents and rescans never lose a document.

## Chunks

`{"id": "ops#run", "doc": "ops", "section": "Run", "text": "...", "citations": ["Makefile:4-5"], "symbols": [], "language": "en", "status": "current"}`. `status` is `stale` for chunks of a stale document. Document sections are split at `##`; each scanned file also gets a chunk with its summary and symbols.

## Versions

- **1.1**: chunk `status`, finding `end_line`, citation candidates, table-row labels, atomic locked writes. 1.0 packs still load: a chunk without `status` is `current`, a finding without `end_line` covers one line.
- **1.0**: first format.

Full field list: [specs/001-ragpack-core/data-model.md](../specs/001-ragpack-core/data-model.md).
