# Feature Specification: Fresh and verified pack knowledge

**Feature Branch**: `007-freshness-validation`

**Created**: 2026-12-23

**Status**: Implemented

**Input**: User description: "Keep pack knowledge fresh and verified: track freshness per cited line range (not only per file) with citation re-anchoring when cited lines move but their content is unchanged; a `ragpack check <pack> [--exit-code]` command that reports stale documents and broken citations for CI; Mermaid syntax and node-path validation plus lexical claim–citation support checks in write_doc (a cited range must share meaningful terms with the sentence citing it; report weak support as warnings, never reject honest docs)."

## Executive Summary

A written document goes stale today when any file it cites changes, even when the edit is far from the cited lines. In an active repository almost every document goes stale after a few commits, so agents learn to ignore the `stale` flag, and nobody can tell in CI whether the pack still matches the code. Documents can also carry Mermaid diagrams that do not render, node labels that name files that do not exist, and citations that point at lines unrelated to the sentence citing them. This feature tracks freshness per cited line range, moves citations along when their lines move, adds a `ragpack check` command for CI, and checks diagrams and citation support when a document is written.

## Clarifications

### Session 2026-12-23 (autonomous)

The user asked for an autonomous run without confirmations; each question was answered with the recommended option.

- Q: What is hashed for a cited range? → A: The cited lines of the secret-redacted file text (the same text `read_file` returns), each line with its whitespace collapsed, joined with `\n`, hashed with sha256 and shortened to 16 hex characters. Hashing redacted text means no value derived from a secret is stored; a change inside a redacted line is not seen (documented).
- Q: Where are the range hashes stored? → A: As `anchors` (`{citation: hash}`) in the document frontmatter and in its manifest entry. A whole-file citation (`[path]`) maps to `null` and keeps file-level freshness.
- Q: When is a document stale after a rescan? → A: When the content of one of its anchored ranges changed or its file was removed; when a whole-file citation's file changed; or, for `modules/<name>`, when a file of that module was added, removed or changed (feature 003 rule). A document already stale stays stale until it is rewritten.
- Q: What if the cited content moved? → A: When the range content is no longer at its lines but the same content (same number of lines, same hash) is found elsewhere in the same file, the citation is re-anchored: the body, `citations` and `anchors` of the stored document and the manifest entry get the new line numbers. When several places match, the one nearest the old start wins. Re-anchoring alone does not make a document stale.
- Q: What about documents written before this feature? → A: They have no `anchors`; they keep file-level staleness (any change to a cited file). Rewriting the document adds anchors. Packs of format 1.0–1.2 still load.
- Q: Which pack format? → A: `1.3`, additive: `anchors` in document frontmatter and manifest entries, `stale_citations` in manifest entries. A 1.2 pack is rescanned in full (code-map reuse needs the same format).
- Q: What does `ragpack check` compare? → A: The pack against the repository as it is now, read through `repo_root` (no rescan): manifest status, each citation of each written document (file still scanned and present, lines within the file), anchored ranges (same content, moved, or changed), unanchored citations (file sha256 against the manifest) and module files. Files added since the last scan are seen only after a rescan, so CI runs `ragpack scan` then `ragpack check`.
- Q: Which exit codes? → A: 0 when the run completes. With `--exit-code`, 1 when any document is stale or any citation is broken; a moved citation alone is not a failure (the next scan re-anchors it). Errors keep the CLI codes (1 user error, 2 internal failure).
- Q: May `ragpack check` print file content? → A: No. It reports document IDs, citations, line numbers and reasons only.
- Q: Which Mermaid problems reject a document? → A: Only certain ones: a block with no diagram, a first statement that is not a known diagram type, and, in `graph`/`flowchart` diagrams, an odd number of double quotes or unbalanced `()`/`[]`/`{}` on a line. These are returned in `diagram_errors` and also in `citation_errors` (so existing retry loops fix them) and the document is not saved. Quote and `()`/`[]` imbalance in other diagram types and node labels naming paths that were not scanned are warnings (`diagram_warnings`).
- Q: Which node labels look like repository paths? → A: Tokens in a Mermaid line (HTML tags such as `<br/>` removed, URLs ignored) that contain `/` and either end with `/` (a folder) or end in a file extension that starts with a letter. A path matches when it is a scanned file or a folder prefix of one (a leading `./` is ignored).
- Q: What counts as support for a citation? → A: The sentence (paragraph sentence, list item or table row) and the redacted cited lines plus the cited path's name parts are reduced to content words (letters and digits, camelCase and snake_case split, lowercased, at least 3 characters, stop words removed, simple suffix stemming as in search). A sentence with at least two content words whose ranged citations share none of them gets a `support_warnings` entry. Whole-file citations are not checked. Warnings never block a write and never quote cited content.
- Q: Does `query` or the index change? → A: No. Chunk citations come from the stored body, so re-anchored citations reach the index on the next build (a scan rebuilds it).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Documents stay fresh while unrelated lines change (Priority: P1)

A developer edits a function far from the lines a document cites, or inserts lines above them, and rescans. The document stays `written`; citations whose lines moved now point at the new line numbers. Only a document whose cited lines really changed goes stale.

**Why this priority**: A stale flag that fires on every edit is ignored; freshness per range makes it trustworthy and keeps citations clickable.

**Independent Test**: Write a document citing a range, change another part of the file, rescan: still written. Insert lines above the range, rescan: still written and the citation moved in body, metadata and manifest. Change the cited lines, rescan: stale with the citation listed. A document without anchors goes stale on any change of a cited file.

**Acceptance Scenarios**:

1. **Given** a written document citing `a.py:3-5`, **When** lines outside 3-5 change and the repository is rescanned, **Then** the document stays `written`.
2. **Given** the same document, **When** two lines are inserted above line 3 and the repository is rescanned, **Then** the document stays `written` and cites `a.py:5-7` in its body, frontmatter and manifest entry.
3. **Given** the same document, **When** line 4 changes, **Then** the document is `stale` and its manifest entry lists `a.py:3-5` in `stale_citations`.
4. **Given** a document written before this feature (no `anchors`), **When** a cited file changes, **Then** it is `stale` as before.
5. **Given** a module document, **When** a file of the module is added, removed or changed, **Then** it is `stale` as before.

---

### User Story 2 - CI fails when the pack no longer matches the code (Priority: P2)

A team runs `ragpack check <pack> --exit-code` in CI. It lists stale documents and broken citations and fails the job when there are any; `--json` gives a machine-readable report. It never prints repository content.

**Why this priority**: Freshness is only useful when someone acts on it; CI is where teams act.

**Independent Test**: On a fresh pack, `check --exit-code` exits 0. Change cited lines without rescanning: exit 1 and the document listed as stale. Delete a cited file: the citation listed as broken. Move cited lines: listed as moved, exit 0. JSON output parses and contains no cited content or secret values.

**Acceptance Scenarios**:

1. **Given** a fresh pack, **When** `ragpack check --exit-code` runs, **Then** it exits 0 and reports every written document as fresh.
2. **Given** a cited range whose content changed, **When** the check runs, **Then** the document is reported stale and the exit code with `--exit-code` is 1 (0 without it).
3. **Given** a cited file that was deleted or shortened below the cited lines, **When** the check runs, **Then** the citation is reported broken.
4. **Given** cited lines that only moved, **When** the check runs, **Then** the citation is reported moved with its new range and the exit code is 0.
5. **Given** `--json`, **When** the check runs, **Then** the output is one JSON object with `ok`, `documents`, `fresh`, `stale`, `broken_citations` and `moved_citations`.

---

### User Story 3 - write_doc catches broken diagrams and unsupported citations (Priority: P3)

An agent writes a document with a Mermaid diagram and cited claims. A diagram that cannot render is rejected with a message the agent can fix; a diagram node naming a file that does not exist, and a sentence whose cited lines share no words with it, come back as warnings while the document is saved.

**Why this priority**: Diagrams and citations are where agent-written docs most often go wrong silently; catching them at write time is cheapest.

**Independent Test**: Write a document with a block starting `grpah TD`: rejected with a diagram error. With an unclosed `[` in a flowchart: rejected. With a node `src/missing.py`: saved with a diagram warning. With a sentence about "database migrations" citing `Makefile:6-7`: saved with a support warning. An honest document with valid diagrams and matching citations has no warnings.

**Acceptance Scenarios**:

1. **Given** a Mermaid block with an unknown diagram type, **When** `write_doc` runs, **Then** the document is not saved and `diagram_errors` explains the problem.
2. **Given** a flowchart line with unbalanced brackets or quotes, **When** `write_doc` runs, **Then** the document is not saved.
3. **Given** a node label naming a path that was not scanned, **When** `write_doc` runs, **Then** the document is saved and `diagram_warnings` names the path.
4. **Given** a sentence that shares no content word with its cited lines, **When** `write_doc` runs, **Then** the document is saved and `support_warnings` names the sentence start and the citation.
5. **Given** a document whose sentences match their citations, **When** `write_doc` runs, **Then** `support_warnings` and `diagram_warnings` are empty.

### Edge Cases

- A cited range that now runs past the end of the file: changed (stale on rescan; broken in `ragpack check`).
- The same content twice in a file after an edit: the match nearest the old start is used.
- A cited file renamed: the old path is removed, so the document is stale (and the citation broken in `check`).
- A citation that appears several times in a body: every occurrence is re-anchored.
- Two citations in one document where one moves onto the other's old lines: all replacements are applied in one pass, so neither is applied twice.
- A document written while a scan runs: kept as written by that call (feature 003 rule); it is not re-anchored by that scan.
- The repository folder is missing when `write_doc` runs: the document is saved without anchors (file-level freshness) and without support warnings.
- Mermaid frontmatter (`---` block) and `%%` comments or directives before the diagram type: skipped.
- `erDiagram` cardinality marks (`||--o{`) and `classDiagram`/`stateDiagram` blocks that open `{` on one line and close it on another: not reported as unbalanced.
- Flowchart asymmetric nodes (`A>label]`): not reported as unbalanced.

## Requirements *(mandatory)*

### Functional Requirements

Freshness per range (US1)

- **FR-001**: `write_doc` MUST store, for every citation with a line range, a short hash of the cited lines of the redacted file text (whitespace-normalised) in `anchors` of the document frontmatter and manifest entry; whole-file citations MUST map to `null`.
- **FR-002**: On rescan, a document with `anchors` MUST go stale only when an anchored range's content changed or its file was removed, when a whole-file citation's file changed, or (module documents) when a module file was added, removed or changed.
- **FR-003**: When an anchored range's content is found unchanged at other lines of the same file, the rescan MUST re-anchor the citation in the stored document body, its `citations` and `anchors`, and the manifest entry, choosing the match nearest the old start.
- **FR-004**: A rescan MUST record the changed citations (for documents without anchors, the changed cited files) of a stale document in `stale_citations` of its manifest entry.
- **FR-005**: Documents without `anchors` MUST keep file-level staleness; packs of format 1.0–1.2 MUST still load.
- **FR-006**: The rescan MUST still read each listed file once (feature 004 FR-001); re-anchoring uses the text of that read.
- **FR-007**: The pack format version MUST become `1.3`, documented in `docs/pack-format.md`.

Check command (US2)

- **FR-008**: `ragpack check <pack>` MUST report, for each written document, whether it is fresh or stale (with reasons), and list broken citations (file no longer scanned or missing, lines outside the file) and moved citations (with the new range).
- **FR-009**: `ragpack check` MUST read the repository through `repo_root` and only files listed in the manifest, and MUST NOT print file content.
- **FR-010**: With `--exit-code`, the command MUST exit 1 when a document is stale or a citation is broken, and 0 otherwise; without it, 0 when the run completes. `--json` MUST print one JSON object.

Write-time validation (US3)

- **FR-011**: `write_doc` MUST reject a document with a Mermaid block that is empty, does not start with a known diagram type, or (graph/flowchart) has an odd number of double quotes or unbalanced brackets on a line; the errors MUST be returned in `diagram_errors` and in `citation_errors`.
- **FR-012**: `write_doc` MUST return `diagram_warnings` for quote and bracket imbalance in other diagram types and for node labels that look like repository paths but are neither scanned files nor folders of scanned files.
- **FR-013**: `write_doc` MUST return `support_warnings` for each cited sentence with at least two content words that shares no content word with its ranged citations (redacted lines and path name parts); warnings MUST NOT block the write and MUST NOT quote cited content.
- **FR-014**: `write_doc` MUST keep its existing result keys (`ok`, `citation_errors`, `inferred_items`, `redacted_lines`).

Fix

- **FR-015**: Unquoted assignment values that are a number or a lowercase word followed by a comma (Go struct fields such as `tokens: capacity,`) MUST NOT be redacted.

### Key Entities

- **Anchor**: a citation with a line range and the 16-hex hash of its redacted, whitespace-normalised lines.
- **Manifest document entry**: gains `anchors` (`{citation: hash | null}`) and `stale_citations` (list, only when stale by range).
- **Document frontmatter**: gains `anchors`.
- **Check report**: `{ok, documents, fresh, stale: [{doc_id, reasons}], broken_citations: [{doc_id, citation, reason}], moved_citations: [{doc_id, citation, now}]}`.

## Non-Functional Requirements

- **NFR-001 (Security)**: No stored hash or printed report carries file content; hashes are computed from redacted text (Constitution III).
- **NFR-002 (Local-first)**: No new dependency; standard library only (Constitution II, V).
- **NFR-003 (Performance)**: A rescan reads each file once; only changed files cited by anchors keep their text in memory until anchors are checked.
- **NFR-004 (Simplicity)**: Functions stay at or under 50 lines.
- **NFR-005 (Compatibility)**: Public names and result shapes keep working (`pack.write_doc`, `pack.scan`, MCP `write_doc`).

## Non-Goals

- Semantic (model-based) claim verification; the support check is lexical.
- Rendering Mermaid with the real parser (it is a JavaScript library; ragpack stays Python-only).
- Detecting files added since the last scan in `ragpack check` without a rescan.
- Auto-rewriting stale documents.
- Changing MCP tool signatures (the MCP server belongs to a parallel feature).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In the test repository, edits outside cited ranges and line insertions above them leave documents `written`; edits inside cited ranges make them `stale` (100% of the test cases).
- **SC-002**: `ragpack check --exit-code` exits 0 on a fresh pack and 1 after a cited range changes, in tests on Windows and Linux CI.
- **SC-003**: The Mermaid diagrams ragpack itself generates (`tree.md`) and those in `docs/` pass the validator with no errors.
- **SC-004**: An honest document (sentences that describe their cited lines) gets no support warning; an unrelated citation gets one.

## Acceptance Criteria

- [x] AC-1: Range hashes stored on write; whole-file citations null (FR-001).
- [x] AC-2: Unrelated edits keep documents written; changed ranges make them stale with `stale_citations` (FR-002, FR-004).
- [x] AC-3: Moved ranges are re-anchored in body, frontmatter and manifest (FR-003).
- [x] AC-4: Documents without anchors and module documents keep the old rules; older packs load (FR-005).
- [x] AC-5: One read per file still holds; format 1.3 documented (FR-006, FR-007).
- [x] AC-6: `ragpack check` reports stale, broken and moved citations without content; exit codes and JSON as specified (FR-008–FR-010).
- [x] AC-7: Broken Mermaid rejected; path and bracket warnings returned (FR-011, FR-012).
- [x] AC-8: Support warnings returned and never blocking; existing result keys kept (FR-013, FR-014).
- [x] AC-9: `tokens: capacity,` is not redacted (FR-015).

## Assumptions

- Cited files are UTF-8 text (other bytes are decoded with replacement, as the scan does).
- The repository location in `repo_path.json` is current when `write_doc` and `ragpack check` run.
