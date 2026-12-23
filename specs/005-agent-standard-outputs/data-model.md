# Data model: Agent-standard outputs and token budgets (format 1.2)

## Manifest (changed)

| Field | Type | Notes |
|---|---|---|
| `pack_format_version` | `"1.2"` | was `1.1` |
| `language` | string | from `ragpack.toml` `language`, default `en` |
| `tokenizer` | string | `BAAI/bge-small-en-v1.5` or `estimate-chars/4`; set by `index.build` |
| `skipped_checks[]` | | may contain `{"check": "sbom", "reason": ...}` |

## Document frontmatter (changed)

Adds `tokens` (integer, tokens of the body). Absent in 1.0/1.1 documents.

## Chunk (changed)

Adds `tokens` (integer, tokens of `text`); `language` follows the manifest.

## Query hit (changed)

Adds `tokens`; `truncated: true` only on a hit cut to fit `max_tokens`.

## steering.json (new)

```json
{"config": {"focus": "...", "instructions": "...", "language": "vi",
            "pages": [{"id": "data-model", "title": "Data model", "brief": "..."}]},
 "warnings": ["unknown key 'foo'"]}
```

## findings.sarif (new)

SARIF 2.1.0 log; one run per tool that ran (`gitleaks`, `osv-scanner`, `semgrep`, `ragpack-builtin`). Result: `ruleId`, `ruleIndex`, `level`, `message.text`, `locations` (uri relative to `%SRCROOT%`, region when a line is known), `partialFingerprints["ragpack/v1"]`, `properties.severity`.

## sbom.cdx.json (new)

CycloneDX 1.5 JSON as produced by osv-scanner, every string path-scrubbed and redacted.

## Write-back files (new, patch only)

`AGENTS.md`, `CLAUDE.md`, `SKILL.md`, `rules/<module>.md` under `ragpack/.ai-context/`; optional one line in the repository-root `AGENTS.md` or `CLAUDE.md`.

## Documents

`pages/<id>`: extra document from `ragpack.toml`, status `pending` → `written` like model documents.
