# Contract changes: MCP tools (feature 004)

Base contracts: [001 mcp-tools](../../001-ragpack-core/contracts/mcp-tools.md), [003 changes](../../003-hardening/contracts/mcp-tools.md).

- **All tools**: results are compact JSON (`separators=(",", ":")`, no indentation). Plain-text results (`get_tree`, `read_file`) are unchanged. Every result is still secret-redacted before it is serialised.
- **`get_codemap(pack, module=None, offset=0, limit=200)`**: returns one page:

  ```json
  {"items":[...],"total":412,"offset":0,"next_offset":200}
  ```

  `items` are modules (no `module`) or the file entries of one module. `limit` is clamped to 1..1000; `next_offset` is `null` on the last page; an offset past the end returns an empty page. File entries may carry `parsed: false` when the budget skipped their symbols.
- **`scan`**: unchanged signature and summary keys; `skipped_checks` may list `codemap-symbols` (files not parsed), scanners stopped at the budget, `index` and `vector-search` ("profile time budget exceeded").
- **`build_index`**: result gains `embedded` and `reused` (chunk counts).
- **`query`**: unchanged result fields; answers from an in-memory index that is rebuilt when `chunks.jsonl` or `vectors.npy` changes.
