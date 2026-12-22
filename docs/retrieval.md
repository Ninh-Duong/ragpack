# Retrieval

`ragpack query <pack> "<question>"` and the MCP `query` tool return the top chunks with citations.

- **Chunks**: each written document split at `##` headings, plus one chunk per scanned file (language, role, summary line, symbols).
- **Keyword search**: BM25 over tokens that split camelCase and snake_case and strip common suffixes, so exact function and file names rank well.
- **Vector search**: `BAAI/bge-small-en-v1.5` (ONNX, CPU) from `assets/models`, loaded offline. Without the model, search is keyword-only and the manifest lists `vector-search` as skipped.
- **Fusion**: reciprocal rank fusion of the two rankings (k = 60).

Run `ragpack index <pack>` (or `build_index`) after writing documents; `scan` and `generate` do it for you.
