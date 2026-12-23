# Contract changes: MCP tools, resources and prompts (feature 008)

Base contracts: [001 mcp-tools](../../001-ragpack-core/contracts/mcp-tools.md), [004 changes](../../004-incremental-scan/contracts/mcp-tools.md).

## Tools

| Tool | Input | Output |
|---|---|---|
| `get_doc` (new) | `pack`, `doc_id` | Markdown body of a document listed in the manifest (`tree`, `security`, `overview`, `architecture`, `usage`, `ops`, `modules/<name>`, `pages/<id>`); error `unknown document '<id>'; documents: ...` for other ids, `document '<id>' is pending` when not written yet |
| `get_tree` (deprecated) | `pack` | same as `get_doc(pack, "tree")`; kept for one release, removed in the next |
| `impact` (new) | `pack`, `base=None` | `{"base":"HEAD","changed":[paths],"modules":[names],"documents":[ids],"importers":[paths]}`; error `invalid base revision '<base>'` or `git diff failed: <reason>` |
| `get_codemap` | unchanged | file entries gain `import_names` and `imports`; modules gain `depends_on` |

The `tree` document gains `## Module dependencies` (Mermaid `graph LR`) and `## Most imported files`.

## Resources

| URI | MIME type | Content |
|---|---|---|
| `ragpack://packs` | `application/json` | `list_packs()` entries, each with `name` (the pack folder name) |
| `ragpack://packs/{pack}/llms.txt` | `text/plain` | the pack's `llms.txt`; error when not built |
| `ragpack://packs/{pack}/docs/{+doc_id}` | `text/markdown` | same text as `get_doc(pack, doc_id)` |

`{pack}` is a folder name under the data directory's `packs/` (no separators, no leading dot). All resource text is secret-redacted.

## Prompts

| Name | Arguments | Content |
|---|---|---|
| `write-pending-docs` | `repo`, `profile="standard"` | one user message: scan → read `get_doc(pack, "tree")` and `get_codemap` → for each pending document `read_file` then `write_doc` with citations, fixing `citation_errors` → `build_index` → check with `query` |

## Server instructions

Mention `get_doc(pack, 'tree')` instead of `get_tree`, the `impact` tool and the prompt.
