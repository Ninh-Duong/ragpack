# Retrieval

`ragpack query <pack> "<question>"` and the MCP `query` tool return the top chunks with citations.

- **Chunks**: each written document split at `##` headings, plus one chunk per scanned file (language, role, summary line, symbols).
- **Keyword search**: BM25 over tokens that split camelCase and snake_case and strip common suffixes, so exact function and file names rank well.
- **Vector search**: an INT8 copy of `BAAI/bge-small-en-v1.5` (ONNX, CPU) from `assets/models`, loaded offline. Vectors made by another model or copy are ignored until the next index build (`embedding_model` in the manifest). Without the model, search is keyword-only and the manifest lists `vector-search` as skipped.
- **Fusion**: reciprocal rank fusion of the two rankings (k = 60).
- **Freshness**: each hit carries `status`. A hit from a document that went stale on rescan (a cited file, or a file of its module, was changed, added or removed) is `stale`; everything else is `current`.

- **Token budgets**: each hit carries `tokens`. `query --max-tokens N` (MCP `max_tokens`) keeps hits in rank order while their tokens sum to at most N; when the first hit alone is larger, it is cut to fit and marked `truncated: true`. MCP `read_file(..., max_tokens=N)` returns whole lines up to N tokens and ends with `... truncated at max_tokens=N: continue with start=<line>`. See [pack-format.md](pack-format.md#tokens) for how tokens are counted.

## Speed

- **Embedding reuse**: building the index keeps the vector of every chunk whose text (by sha256) is in the previous index of the same model, and embeds only new text, in batches of 256. During a scan, embedding stops between batches when the profile budget runs out; the finished vectors are kept and searched, `vector-search` is listed as skipped ("profile time budget exceeded"), and the next index build embeds only the missing chunks.
- **Query cache**: the first query of a pack in a process loads the chunks, builds BM25 postings (term → chunks) and normalises the vectors; later queries reuse them and score only chunks that contain a query term. The cache is rebuilt when `chunks.jsonl` or `vectors.npy` changes (modification time or size); the stale status is re-read when `manifest.json` changes. Up to 8 packs stay cached. The long-running MCP server benefits most: warm queries over 20,000 chunks answer in a few milliseconds keyword-only, well under 200 ms with vector search (see `specs/004-incremental-scan/research.md`).

## Context for the writer

`ragpack generate` (and `scan` with an own model) picks the files it sends for each document in this order: the README, entry points, then files by PageRank over the import graph (files much of the code imports come first), then path; a file that no longer fits the context limit is left out. Generated and data files ([roles](pack-format.md#roles)) are never sent; the prompt names them. Packs without an import graph (format before 1.3) keep path order.

Claude Code gets up to 400,000 characters per document (40,000 per file), own models 60,000 (8,000 per file). Files that were cut or left out are named in the prompt. When an answer has wrong citations, Claude Code corrects it once in the same session, without getting the files again; own models get the whole prompt again.

Run `ragpack index <pack>` (or `build_index`) after writing documents; `scan` and `generate` do it for you.
