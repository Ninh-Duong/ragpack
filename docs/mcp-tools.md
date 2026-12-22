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
| `profiles()` | limits and budgets of each profile |
| `scan(repo, profile="standard")` | deterministic scan; returns pending documents with a brief each |
| `get_tree(pack)` | annotated folder tree |
| `get_codemap(pack, module=None)` | modules, or files and symbols of one module |
| `read_file(pack, path, start=1, end=None)` | redacted, numbered lines (max 400 per call) |
| `get_findings(pack, min_severity="low")` | security findings |
| `write_doc(pack, doc_id, title, body)` | save a document; returns `citation_errors` and `inferred_items` |

## Using a pack

| Tool | Purpose |
|---|---|
| `build_index(pack)` | rebuild chunks, embeddings, `llms.txt` |
| `query(pack, question, k=5)` | hybrid search; chunks with citations |
| `eval_check(pack, items)` / `eval_record(pack, verdicts)` | self-evaluation, see [evaluation.md](evaluation.md) |
| `write_back(pack, repo)` | `.patch` under `ragpack/.ai-context/`, see [write-back.md](write-back.md) |
| `list_packs()` | packs in the data directory |
