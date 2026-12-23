# Data model changes: pack format 1.1

Only changes from [001 data-model](../001-ragpack-core/data-model.md) are listed.

## Manifest
- `pack_format_version`: `"1.1"`.
- Written atomically under `manifest.json.lock`.

## Finding (`findings.json`)
| Field | Type | Notes |
|---|---|---|
| `end_line` | integer or null | last line of the finding; equals `line` for single-line findings; null when `line` is null. 1.0 files lack it: treat as `line`. |

## Chunk (`chunks.jsonl`)
| Field | Type | Notes |
|---|---|---|
| `status` | `"current"` or `"stale"` | from the document status (`written` → `current`); file chunks are `current`. Missing in 1.0: `current`. |

## Query hit
`{chunk_id, text, citations, score, status}`.

## Document staleness
A document becomes `stale` on rescan when a changed, added or removed file is cited by it, or, for `modules/<name>` documents, belongs to module `<name>`.

## Registry (`repos.json`)
Unchanged fields; written atomically under `repos.json.lock`.
