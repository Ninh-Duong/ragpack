# Data model: feature 004

Pack format `1.2` adds two optional fields; every other entity is unchanged ([pack format](../../docs/pack-format.md)).

## Manifest

| Field | Type | Change |
|---|---|---|
| `pack_format_version` | string | `"1.2"` |
| `incremental` | object | new: `files_parsed`, `files_reused`, `chunks_embedded`, `chunks_reused` (integers) for the last scan and index build |
| `embedding_model` | string or null | now carried over from the previous manifest during a scan, so a skipped index stage does not hide the vectors that remain |

Rules: a reader that finds no `incremental` treats the pack as written by a full scan. A rescan reuses code-map entries only when the previous manifest has the same `pack_format_version` and `ragpack_version`.

## Code-map file entry (`codemap.json` → `files[]`)

| Field | Type | Change |
|---|---|---|
| `parsed` | `false` (absent otherwise) | new: symbols were not extracted because the time budget ran out; the next scan parses the file again |

## Embedding reuse key

`sha256(chunk text)` (UTF-8). Computed from the previous `chunks.jsonl` at build time; not stored. A previous vector is reused when the previous manifest's `embedding_model` equals the current model and `vectors.npy` has one row per previous chunk.

## Query cache (memory only)

| Key | Value |
|---|---|
| resolved pack path | stamp `((mtime_ns, size) of chunks.jsonl, of vectors.npy)`; chunks; BM25 postings `{term: [(chunk index, term frequency)]}`; chunk lengths; average length; unit-normalised vectors or none |
| resolved pack path (stale set) | manifest stamp; ids of documents with status `stale` |

At most 8 packs are cached; the oldest entry is dropped first. Nothing is written to disk.

## State transitions

- File: `new | changed` → parsed; `unchanged` (same sha256, same version, not `parsed: false`) → reused; parse skipped by budget → `parsed: false` → parsed on the next scan.
- Chunk: text sha256 seen in the previous index → vector reused; otherwise embedded (or vector search skipped when the deadline passes or no model is installed).
