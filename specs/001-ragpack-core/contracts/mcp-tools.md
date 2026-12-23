# Contract: MCP tools

Server name `ragpack`, stdio transport. Updated by feature 003: `profiles` removed (summarised in `scan`), `query` hits carry `status`. Updated by feature 008: `get_doc`, `impact`, resources and a prompt ([changes](../../008-code-graph-mcp-surface/contracts/mcp-tools.md)). Every tool result is secret-redacted. `pack` arguments accept a pack folder or repository path. Errors return an MCP tool error with a one-line reason.

## Agent workflow

```mermaid
sequenceDiagram
  participant A as Agent
  participant R as ragpack MCP
  A->>R: scan(repo, profile)
  R-->>A: pack, pending docs with briefs, summary
  loop each pending doc
    A->>R: get_doc(tree) / get_codemap / read_file
    A->>R: write_doc(pack, doc_id, title, body)
    R-->>A: citation check result (errors → fix and retry)
  end
  A->>R: build_index(pack)
  A->>R: query(pack, question)
```

## Tools

| Tool | Input | Output |
|---|---|---|
| `scan` | `repo`, `profile="standard"` | `{pack, revision, summary, pending: [{doc_id, brief}], skipped_checks}` |
| `get_doc` | `pack`, `doc_id` | a document listed in the manifest (Markdown) |
| `get_tree` | `pack` | deprecated alias of `get_doc(pack, "tree")` (one release) |
| `impact` | `pack`, `base=None` | `{base, changed, modules, documents, importers}` |
| `get_codemap` | `pack`, `module=None` | modules, or files and symbols of one module |
| `read_file` | `pack`, `path`, `start=1`, `end=None` | redacted text with line numbers (max 400 lines per call) |
| `get_findings` | `pack`, `min_severity="low"` | findings |
| `write_doc` | `pack`, `doc_id`, `title`, `body` | `{ok, inferred_items, citation_errors}`; saved only when `citation_errors` is empty |
| `build_index` | `pack` | `{chunks, vector_search: bool}` |
| `query` | `pack`, `question`, `k=5` | `[{chunk_id, text, citations, score, status}]` |
| `eval_check` | `pack`, `items: [{question, answer, evidence}]` | per item: retrieved chunks and `citation_match` |
| `eval_record` | `pack`, `verdicts: [{index, judge}]` | `{score, total, supported}`; writes `eval/report.json` |
| `write_back` | `pack`, `repo` | `{patch_path, files}` |
| `list_packs` | – | packs with revision, profile, document status |

`brief` tells the agent what a document must cover (for example, ops: install, configure, run, test, deploy) and which code-map entries are relevant.
