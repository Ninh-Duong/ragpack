# Implementation Plan: Fresh and verified pack knowledge

**Branch**: `007-freshness-validation` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/007-freshness-validation/spec.md`

## Summary

`write_doc` hashes each cited line range of the redacted file text and stores the hashes as `anchors`. A rescan keeps the text of changed files that anchored documents cite (from the one file read), checks each anchor, re-anchors moved ranges in the stored documents and marks a document stale only when cited content changed. A new `freshness` module holds anchors, re-anchoring and the `ragpack check` report; a new `validate` module holds the Mermaid and claim-support checks that `write_doc` runs. Pack format 1.3.

## Technical Context

**Language/Version**: Python ≥ 3.11

**Primary Dependencies**: unchanged; stdlib `hashlib`, `re`

**Storage**: pack folder (`manifest.json` entries and document frontmatter gain `anchors`)

**Testing**: pytest, offline, on the `sample_repo` fixture

**Target Platform**: Windows 10+ and Linux

**Project Type**: library + CLI + MCP server

**Performance Goals**: no extra file read during a rescan; `ragpack check` reads each cited or module file once

**Constraints**: functions ≤ 50 lines; no edits to `codemap.py`, `llm.py`, `mcp_server.py` (parallel feature); `cli.py` edits additive (`check` subcommand, exit code from a command); public result shapes kept

**Scale/Scope**: 2 new modules (`freshness.py`, `validate.py`), changes in `pack.py`, `cli.py`, `redact.py`; 4 docs pages

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.* Constitution v1.1.0.

| Principle | Check | Result |
|---|---|---|
| I. Spec First | `specs/007-freshness-validation/` with spec, clarifications, plan, tasks before code | Pass |
| II. Local-first | No dependency, no network; `check` reads the local repository only | Pass |
| III. No secrets in packs | Hashes are computed from redacted text; `check` prints IDs, citations and reasons, never content; support warnings quote only the agent's own (redacted) sentence | Pass |
| IV. Standard, reproducible output | Format 1.3 documented; re-anchoring is deterministic (nearest match); older packs load | Pass |
| V. Simplicity | Lexical checks with regexes and sets; no Mermaid parser, no model | Pass |
| VI. Agent-first | `write_doc` returns machine-readable warnings an agent can act on; `check --json` for pipelines | Pass |
| Quality gates | English, offline tests for success and failure paths, docs updated in the same change, no local paths | Pass |

Re-check after design: Pass (Complexity Tracking empty).

## System Architecture & Data Flow

```mermaid
flowchart TD
  W[write_doc] --> V[validate.mermaid: errors reject, warnings return]
  W --> C[check_citations]
  W --> R[freshness.cited_lines: redacted text of cited files]
  R --> A[anchors: citation to hash]
  R --> S[validate.support: shared content words]
  A --> D[(doc frontmatter + manifest entry)]
  scan[scan file pass] -->|changed files cited by anchors| T[texts kept]
  T --> RA[freshness.check_anchors: same, moved or changed]
  RA --> DOCS[_documents: stale only when cited content changed]
  RA --> MV[freshness.apply_moves: rewrite citations]
  DOCS --> D
  MV --> D
  CK[ragpack check] --> RP[freshness.report: repo now vs pack]
  D --> RP
```

### Design decisions

1. **Anchor hash (`freshness.py`)**: `range_hash(lines)` = first 16 hex of sha256 over the lines with whitespace collapsed, joined by `\n`. Lines come from `redacted_lines(text, flagged)` = `redact_text(text, flagged)` split on `\n`, with `flagged` = the manifest redaction lines of the file (the same text as `read_file`).
2. **On write (`pack.write_doc`)**: after the citation check, `freshness.cited_lines(pack, manifest, cites)` reads each cited file once through `repo_root` (only manifest files; `None` when the repository is missing). `anchors` = `{cite: hash}` for ranged citations, `{cite: None}` for whole-file ones. Stored in frontmatter and the manifest entry. Missing repository → no `anchors` key (file-level).
3. **On rescan (`pack._FilePass`, `pack.scan`)**: `_FilePass` gets `watch` = files cited by anchors of previous documents and keeps the decoded text of a watched file whose hash changed. After redactions are merged, `freshness.check_anchors(old_docs, texts, redactions)` returns `{(cite, hash): "same" | "changed" | new cite}` for anchors in changed files (removed files → "changed").
4. **Staleness (`pack._documents`)**: a helper `_hit(prev, changed, results)` returns stale citations: legacy entries (no `anchors`) → cited paths in `changed`; entries with anchors → whole-file citations of changed paths plus anchored citations whose result is "changed". Module rule unchanged. `stale_citations` stored when non-empty.
5. **Re-anchoring (`freshness.apply_moves`)**: for each saved entry (not written during the scan) with moved citations, rewrite the stored document: one `CITATION.sub` pass with a mapping, `citations` and `anchors` remapped; then the manifest entry's `anchors`. Runs inside `_save_scan` under the manifest lock.
6. **Check (`freshness.report`)**: per written document, from its frontmatter: manifest status; each citation candidate in the body (`[path]` with `/` or an extension) → broken when the path is not in the manifest files or missing in the repository, or its lines are outside the current file; anchored → same / moved (new range) / changed (stale); unanchored → current file sha256 vs manifest; module documents → module files' sha256 vs manifest. Files are read at most once per run.
7. **CLI (`cli.py`)**: `check` subcommand with `--exit-code`; `main` returns `args.func(args) or 0` so a command can return an exit code. Text output lists stale and broken items.
8. **Mermaid (`validate.py`)**: fenced ```mermaid blocks; skip a leading `---` block and `%%` lines; first word must be a known type. graph/flowchart, per line: odd `"` → error; quoted text removed, `\w>` treated as `[`, unbalanced `()[]{}` → error. Other types, per line: odd `"` or unbalanced `()[]` → warning (`{}` not counted: class, state and ER diagrams use it across lines and in cardinality marks). Path tokens (`<...>` tags removed, `://` skipped) checked against scanned files and their folders → warning.
9. **Support (`validate.py`)**: units = paragraph sentences (split on `. ` followed by a capital), list items and table rows outside fences; citations removed from the unit text before tokenizing; terms via the search tokenizer style (camelCase split, lowercase, stemming), minus stop words, length ≥ 3. Cited side: redacted lines of ranged citations plus path parts. A warning per unit with ≥ 2 terms and no shared term: `"<first 60 chars>…" shares no terms with [cite]`.
10. **Redaction fix (`redact.py`)**: `\d+,?|[a-z]+,?` in `_REFERENCE`.

## Data Models & Interface Contracts

See [data-model.md](data-model.md) and [contracts/](contracts/). Summary:

- Manifest document entry: `+ anchors {citation: hash | null}`, `+ stale_citations [citation]`; `pack_format_version: "1.3"`
- Document frontmatter: `+ anchors`
- `pack.write_doc(...)` → existing keys `+ support_warnings, diagram_warnings, diagram_errors`
- CLI: `ragpack check <pack> [--exit-code] [--json]`

## Project Structure

### Documentation (this feature)

```text
specs/007-freshness-validation/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/cli.md, contracts/mcp-tools.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
src/ragpack/
├── freshness.py   # new: range hashes, cited lines, anchor checks, re-anchoring, check report
├── validate.py    # new: Mermaid checks, claim-support warnings
├── pack.py        # write_doc anchors and validation; _FilePass watch; _documents per-range staleness; format 1.3
├── cli.py         # check subcommand (additive), command exit codes
└── redact.py      # trailing comma in _REFERENCE
tests/test_freshness.py (new), tests/test_validate.py (new), tests/test_redact_hardening.py
docs/{freshness (new), pack-format, mcp-tools, architecture}.md
```

**Structure Decision**: two small new modules keep `pack.py` focused on the pack format and scan pipeline; both are pure functions over text plus thin pack readers.

## Phased Implementation Strategy

1. **Setup**: baseline tests; redaction fix with its test.
2. **US1** (P1): tests for anchors, unrelated edits, moves, changed ranges, legacy docs, one read → `freshness`, `pack`.
3. **US2** (P2): tests for `check` report and CLI exit codes → `freshness.report`, `cli`.
4. **US3** (P3): tests for Mermaid errors and warnings and support warnings → `validate`, `write_doc`.
5. **Polish**: docs, AST function-length check, convergence.

## Risks & Mitigation

| Risk | Mitigation |
|---|---|
| Hashing redacted text misses an edit inside a secret line | Documented; a secret line edit is rare and never content an agent could cite meaningfully |
| A short repeated block (e.g. `}`) re-anchors to the wrong place | Nearest match to the old start; single-line anchors of very common lines are still deterministic; reviewers see the moved citation in `check` |
| Mermaid false rejections | Only certain errors reject (unknown type, odd quotes, flowchart brackets); everything else is a warning; ragpack's own and docs' diagrams tested |
| Support check flags honest sentences | Warnings only; path parts count as shared terms; units under two content words skipped |
| Extra file reads break the one-read rule | Texts are taken from the existing pass, kept only for changed watched files |

## Complexity Tracking

None.
