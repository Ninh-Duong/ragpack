# Data model: feature 008

Pack format `1.3` adds three fields to `codemap.json`; every other entity is unchanged ([pack format](../../docs/pack-format.md)).

## Code-map file entry (`codemap.json` → `files[]`)

| Field | Type | Change |
|---|---|---|
| `import_names` | list of strings | new: module names the file imports, as written, in first-seen order. Python: dotted names with leading dots for relative imports (`from a import b` adds `a` and `a.b`); JavaScript/TypeScript and Go: the quoted specifiers. Empty when the file was not parsed or its language has no installed parser |
| `imports` | list of strings | new: repository paths the names resolve to, sorted, without the file itself. Recomputed every time the code map is assembled, including for reused entries |

## Module (`codemap.json` → `modules[]`)

| Field | Type | Change |
|---|---|---|
| `depends_on` | list of strings | new: sorted names of other modules whose files this module's files import |

## Manifest

| Field | Type | Change |
|---|---|---|
| `pack_format_version` | string | `"1.3"` |

Rules: a reader that finds no `imports` treats the file as having no edges (PageRank gives every file the same rank; orderings fall back to path order). A 1.2 pack is rescanned in full (incremental reuse needs the same format), which fills the new fields.

## Impact result (not stored)

| Field | Type | Meaning |
|---|---|---|
| `base` | string | revision compared with the working tree (`HEAD` by default) |
| `changed` | list of paths | changed, added, deleted and untracked (not ignored) files, sorted |
| `modules` | list of names | modules of the changed paths (`module_of`), sorted |
| `documents` | list of ids | manifest documents affected: `modules/<name>` of changed modules, documents citing a changed path, and `tree` when anything changed (manifest order) |
| `importers` | list of paths | code-map files importing a changed path, excluding changed paths, sorted |

## PageRank (computed, not stored)

Nodes: every code-map file (plus import targets). Edge: importer → imported. Damping 0.85; dangling nodes spread their rank evenly; power iteration until the L1 change is below 1e-12 or 100 iterations. Order: `(-round(rank, 12), path)`.
