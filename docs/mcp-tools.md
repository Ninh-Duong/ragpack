# MCP tools

Run the server with `ragpack mcp` (stdio). Every tool result passes through secret redaction. A `pack` argument accepts a pack folder or the repository path.

## Agent workflow

```mermaid
sequenceDiagram
  participant A as Agent
  participant R as ragpack
  A->>R: scan(repo, profile)
  R-->>A: pack, pending documents with briefs
  loop each pending document
    A->>R: get_codemap / get_tree / read_file
    A->>R: write_doc(pack, doc_id, title, body)
    R-->>A: ok or citation_errors (fix and retry)
  end
  A->>R: build_index(pack)
  A->>R: query(pack, question)
```

## Building a pack

| Tool | Purpose |
|---|---|
| `scan(repo, profile="standard")` | deterministic scan (`quick`, `standard` or `deep`, see [scan-profiles.md](scan-profiles.md)); returns pending documents with a brief each (steered by `ragpack.toml`, see [ragpack-toml.md](ragpack-toml.md)) and `steering_warnings` |
| `get_tree(pack)` | annotated folder tree |
| `get_codemap(pack, module=None, offset=0, limit=200)` | modules, or files and symbols of one module, one page at a time: `{items, total, offset, next_offset}` (limit 1–1000; `next_offset` is null on the last page) |
| `read_file(pack, path, start=1, end=None, max_tokens=None)` | redacted, numbered lines (max 400 per call; with `max_tokens`, whole lines within the budget and a note with the next start line) |
| `get_findings(pack, min_severity="low")` | security findings |
| `write_doc(pack, doc_id, title, body)` | save a document (secret-redacted); returns `ok`, `citation_errors`, `inferred_items`, `redacted_lines`, `diagram_errors` (Mermaid that cannot render; the document is not saved and the messages are also in `citation_errors`), `diagram_warnings` and `support_warnings` (cited sentences sharing no words with their lines; never blocking). Stores range anchors so rescans track freshness per cited range, see [freshness.md](freshness.md) |

## Using a pack

| Tool | Purpose |
|---|---|
| `build_index(pack)` | rebuild chunks, embeddings (unchanged chunk text reuses its vector), `llms.txt`; returns `embedded` and `reused` counts |
| `query(pack, question, k=5, max_tokens=None)` | hybrid search; chunks with citations, `tokens` and `status` (`current` or `stale`: verify stale hits with `read_file`); `max_tokens` caps the summed tokens, see [retrieval.md](retrieval.md) |
| `eval_check(pack, items)` / `eval_record(pack, verdicts)` | self-evaluation, see [evaluation.md](evaluation.md) |
| `write_back(pack, repo, root_pointer=False)` | `.patch` under `ragpack/.ai-context/` with `AGENTS.md`, `CLAUDE.md`, `SKILL.md` and module rules; `root_pointer` adds one line to the root `AGENTS.md` or `CLAUDE.md`, see [write-back.md](write-back.md) |
| `list_packs()` | packs in the data directory |

Results are compact JSON (no indentation) to save agent tokens, and every result is secret-redacted before it is serialised. `get_tree` and `read_file` return plain text.
