# Contract changes: MCP tools (feature 007)

Base contracts: [001 mcp-tools](../../001-ragpack-core/contracts/mcp-tools.md), [003 changes](../../003-hardening/contracts/mcp-tools.md), [004 changes](../../004-incremental-scan/contracts/mcp-tools.md).

- **`write_doc(pack, doc_id, title, body)`**: unchanged signature. The result keeps `ok`, `citation_errors`, `inferred_items` and `redacted_lines` and gains:
  - `diagram_errors`: certain Mermaid errors (empty block, unknown diagram type, and in a `graph`/`flowchart` diagram an odd number of double quotes or unbalanced brackets on a line). When non-empty the document is not saved; the same messages are also in `citation_errors`.
  - `diagram_warnings`: quote or bracket imbalance in other diagram types, and node labels that look like repository paths but name no scanned file or folder.
  - `support_warnings`: cited sentences that share no content word with their cited lines. Never blocking.

  ```json
  {"ok":true,"citation_errors":[],"inferred_items":0,"redacted_lines":0,"diagram_errors":[],"diagram_warnings":["mermaid block 1: node path src/missing.py is not a scanned file or folder"],"support_warnings":["\"Database migrations run nightly\" shares no terms with [Makefile:6-7]"]}
  ```

- A saved document stores `anchors` (hashes of its cited ranges); on rescan it goes stale only when cited content changes, and citations whose lines moved are updated in place.
- **`scan`**, **`query`**: unchanged result shapes; `query` sees re-anchored citations after the index is rebuilt (a scan rebuilds it).
