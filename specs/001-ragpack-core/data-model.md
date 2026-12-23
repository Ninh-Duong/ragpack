# Data Model: ragpack core

All entities are files in a pack folder. JSON is UTF-8; paths inside a pack are repository-relative with forward slashes.

## Pack folder

```text
<pack>/
├── manifest.json        # Manifest
├── codemap.json         # CodeMap
├── findings.json        # list[Finding]
├── docs/
│   ├── overview.md      # Document (fixed)
│   ├── architecture.md
│   ├── usage.md
│   ├── ops.md
│   ├── security.md      # generated from findings, no model needed
│   ├── tree.md          # annotated folder tree, no model needed
│   └── modules/<module>.md
├── chunks.jsonl         # Chunk per line
├── vectors.npy          # float32 [n_chunks, 384]; row i = chunks.jsonl line i
├── llms.txt
├── llms-full.txt
└── eval/report.json     # EvaluationReport
```

## Manifest

| Field | Type | Rule |
|---|---|---|
| `pack_format_version` | string | `"1.0"` |
| `ragpack_version` | string | |
| `repo` | `{name, path_hash}` | the absolute path is not stored (constitution: no home paths in shared files) |
| `revision` | `{commit, dirty}` | from git |
| `profile` | `"quick"\|"standard"\|"deep"` | |
| `language` | `"en"` | FR-013 |
| `created_at` | ISO 8601 | |
| `writer` | `{kind: "agent"\|"own-model"\|"none", provider?, model?}` | FR-008 |
| `embedding_model` | string or null | null when vector search was skipped |
| `files` | `{path: sha256}` | for incremental rescan |
| `skipped_checks` | `[{check, reason}]` | never empty-by-omission: every check not run is listed |
| `skipped_paths` | `[{path, reason}]` | profile limits, binary, unsupported |
| `documents` | `[{id, path, status}]` | status: `pending` \| `written` \| `stale` |
| `budget` | `{seconds, used, exceeded}` | SC-002 |

## CodeMap

`{ modules: [Module], files: [FileEntry] }`

- **FileEntry**: `path`, `language`, `lines`, `role` (`source`\|`test`\|`config`\|`docs`\|`build`\|`other`), `entry_point` (bool), `symbols: [{name, kind, line_start, line_end}]`.
- **Module**: `name` (top-level folder or package), `path`, `files` (count), `lines`, `languages`, `entry_points`, `has_tests`.

Role and entry-point rules are path and name heuristics (`tests/`, `test_*.py`, `*.spec.ts`, `main`, `__main__`, `cli`, `package.json#bin`, `pyproject.toml#scripts`, `Dockerfile`, …).

## Document

Markdown with JSON frontmatter (valid YAML):

```text
---
{"id": "ops", "section": "ops", "title": "Run and operate", "citations": ["Makefile:1-20"], "inferred": false, "revision": "abc1234", "status": "written"}
---
## Install
Run `make install` [Makefile:3-5].
```

- A citation is `path:start-end` or `path`; it must name a file in `manifest.files` and lines within its length.
- A paragraph or list item without a citation is prefixed `*(inferred)*`; `inferred` is true when any such item exists.
- Format 1.3 (feature 007) adds `anchors` (`{citation: hash | null}`) to the frontmatter and the manifest entry, and `stale_citations` to stale manifest entries; see [007 data model](../007-freshness-validation/data-model.md).

## Chunk (`chunks.jsonl`)

`{"id": "ops#install", "doc": "ops", "section": "Install", "text": "...", "citations": ["Makefile:3-5"], "symbols": [], "language": "en"}`

Chunks are document sections (split at `##`) plus one chunk per source file summarizing its symbols.

## Finding (`findings.json`)

`{"id": "f-001", "tool": "gitleaks"|"osv-scanner"|"semgrep"|"builtin", "type": "secret"|"dependency"|"code", "severity": "critical"|"high"|"medium"|"low"|"info", "path": "src/app.py", "line": 12, "rule": "aws-access-key", "package": null, "version": null, "advisory": null, "message": "...", "fix": "..."}`

Never holds a secret value: messages come from the tool's rule description, and gitleaks runs with `--redact`.

## EvaluationReport (`eval/report.json`)

`{ "score": 0.0-1.0, "total": n, "supported": k, "items": [{"question", "answer", "evidence": ["path:lines"], "retrieved": ["chunk ids"], "citation_match": bool, "judge": "supported"|"unsupported"|null}] }`

An item is supported when `citation_match` is true and `judge` is `supported`.

## State transitions

Document: `pending` → `written` (write_doc passes citation check) → `stale` (a cited file changed on rescan) → `written`.
