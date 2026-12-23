# Data model: feature 007

Pack format `1.3` adds optional fields; every other entity is unchanged ([pack format](../../docs/pack-format.md)).

## Document frontmatter

| Field | Type | Change |
|---|---|---|
| `anchors` | object | new: `{citation: hash}` for every citation with a line range, `{citation: null}` for whole-file citations. Absent when the document was written before format 1.3 or without access to the repository |

## Manifest document entry (`manifest.json` → `documents[]`)

| Field | Type | Change |
|---|---|---|
| `anchors` | object | new: copy of the frontmatter `anchors` |
| `stale_citations` | list of strings | new: citations whose content changed or whose file was removed or changed (whole-file citations); for documents without anchors, the changed cited files. Present only on stale documents |

`pack_format_version` becomes `"1.3"`.

## Anchor hash

`sha256("\n".join(" ".join(line.split()) for line in cited_lines))[:16]`, where `cited_lines` are lines `start..end` of the redacted file text (`redact_text(text, manifest redaction lines)`, split on `\n`).

## Anchor check result (in memory, during a rescan)

Key `(citation, hash)` → `"same"` (content still at its lines), `"changed"` (not found, range past the end, or file removed), or the new citation string (same content at other lines; nearest to the old start).

## Check report (`ragpack check --json`)

```json
{"ok": false, "documents": 6, "fresh": 5,
 "stale": [{"doc_id": "ops", "reasons": ["Makefile:6-7: cited lines changed"]}],
 "broken_citations": [{"doc_id": "usage", "citation": "src/old.py:1-4", "reason": "file not in the scanned repository"}],
 "moved_citations": [{"doc_id": "overview", "citation": "README.md:3-4", "now": "README.md:5-6"}]}
```

`ok` is false when `stale` or `broken_citations` is not empty.

## write_doc result

| Key | Type | Change |
|---|---|---|
| `ok`, `citation_errors`, `inferred_items`, `redacted_lines` | | unchanged (`citation_errors` also carries diagram errors) |
| `diagram_errors` | list of strings | new: certain Mermaid errors; the document is not saved when non-empty |
| `diagram_warnings` | list of strings | new: possible Mermaid problems and unknown node paths |
| `support_warnings` | list of strings | new: cited sentences sharing no content word with their cited lines |

## State transitions

- Anchored citation on rescan: file unchanged → kept; content at same lines → kept; content elsewhere → re-anchored (document stays as it was); content gone or file removed → document `stale`, citation in `stale_citations`.
- Document: `pending` → `written` (anchors stored) → `stale` (cited content changed) → `written` (rewritten, new anchors).
