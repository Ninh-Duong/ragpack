# Retrieval

`ragpack query <pack> "<question>"` and the MCP `query` tool return the top chunks with citations.

- **Chunks**: each written document split at `##` headings, plus one chunk per scanned file (language, role, summary line, symbols).
- **Keyword search**: BM25 over tokens that split camelCase and snake_case and strip common suffixes, so exact function and file names rank well.
- **Vector search**: `BAAI/bge-small-en-v1.5` (ONNX, CPU) from `assets/models`, loaded offline. Without the model, search is keyword-only and the manifest lists `vector-search` as skipped.
- **Fusion**: reciprocal rank fusion of the two rankings (k = 60).
- **Freshness**: each hit carries `status`. A hit from a document that went stale on rescan (a cited file, or a file of its module, was changed, added or removed) is `stale`; everything else is `current`.

- **Token budgets**: each hit carries `tokens`. `query --max-tokens N` (MCP `max_tokens`) keeps hits in rank order while their tokens sum to at most N; when the first hit alone is larger, it is cut to fit and marked `truncated: true`. MCP `read_file(..., max_tokens=N)` returns whole lines up to N tokens and ends with `... truncated at max_tokens=N: continue with start=<line>`. See [pack-format.md](pack-format.md#tokens) for how tokens are counted.

Run `ragpack index <pack>` (or `build_index`) after writing documents; `scan` and `generate` do it for you.
