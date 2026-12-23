# Feature Specification: Agent-standard outputs and token budgets

**Feature Branch**: `005-agent-standard-outputs`

**Created**: 2026-12-23

**Status**: Draft

**Input**: User description: "Emit agent-standard knowledge files and budgets: write-back adds AGENTS.md (under 200 lines), a CLAUDE.md that imports it, SKILL.md with references, and per-module rule files, plus an opt-in --root-pointer that adds one line to the target repository's root AGENTS.md or CLAUDE.md (amends FR-012); token counts in document frontmatter, chunks and llms.txt, with max_tokens on query and read_file using a bundled tokenizer; findings exported as SARIF 2.1.0 without snippets and with partialFingerprints, and a CycloneDX SBOM from osv-scanner; a committed ragpack.toml steering file (focus, instructions, extra pages, output language)."

## Executive Summary

A pack is useful only if agents find it and can afford to read it. Today write-back adds a three-line guide and the pack itself; agents that look for `AGENTS.md`, `CLAUDE.md`, skills or path-scoped rules do not discover the knowledge, agents cannot tell how much of their context window a document costs, security tools cannot consume the findings, and repository owners cannot tell ragpack what matters. This feature emits the files agent tools already look for, counts tokens everywhere content is served, exports findings in the two standard formats security tooling reads (SARIF 2.1.0, CycloneDX), and adds a committed steering file. The pack format moves from 1.1 to 1.2.

## Clarifications

### Session 2026-12-23 (autonomous)

The user asked for an autonomous run without confirmations; each question was answered with the recommended option.

- Q: Where do SKILL.md and the rule files go, given write-back stays under `ragpack/.ai-context/`? → A: `ragpack/.ai-context/SKILL.md` (the folder is the skill; its `docs/` are the references) and `ragpack/.ai-context/rules/<module>.md`. Users copy or link them into `.claude/skills/` or `.cursor/rules/`; writing there would amend FR-012 further than the user asked.
- Q: Which tokenizer counts tokens? → A: The `tokenizer.json` of the bundled embedding model (BAAI/bge-small-en-v1.5), read with the `tokenizers` package, which fastembed already installs. Without the file (no assets, as in tests), a deterministic estimate: `ceil(characters / 4)`. The method is recorded in the manifest (`tokenizer`).
- Q: What does `max_tokens` do on `query` when the first hit alone exceeds it? → A: Return that hit truncated to the budget with `truncated: true`; later hits are dropped once the budget is spent. `read_file` returns whole lines up to the budget and ends with a note naming the next start line.
- Q: Which root file does `--root-pointer` change? → A: `AGENTS.md` at the repository root if it exists, else `CLAUDE.md` if it exists, else a new `AGENTS.md`. The added line is plain text in `AGENTS.md` and an `@` import in `CLAUDE.md`. If the line is already present, nothing changes.
- Q: What makes a SARIF `partialFingerprints` value stable across scans? → A: A SHA-256 over tool, rule, path and, for dependencies, the package name, plus the finding's ordinal among findings with the same tool, rule and path. Line numbers are excluded so edits above a finding do not change it; secret values and line text are never hashed.
- Q: Which SARIF runs are emitted? → A: One run per tool that ran (profile checks not skipped, plus ragpack's built-in redaction scan), including runs with no results.
- Q: Which CycloneDX version? → A: CycloneDX 1.5 JSON from `osv-scanner scan source --format cyclonedx-1-5 --offline` (osv-scanner 2.2.3, pinned in `scripts/fetch_assets.py`). Skipped with a recorded reason when osv-scanner is not in the profile, not installed, finds no package manifests, or fails.
- Q: Which keys does `ragpack.toml` accept? → A: `focus` (string), `instructions` (string), `language` (a BCP 47 tag such as `en` or `vi`) and `[[pages]]` tables with `id`, `title`, `brief`. Unknown keys, wrong types and invalid TOML are reported as warnings in the scan result; the scan continues with the valid keys.
- Q: Does the output language override Constitution's English rule? → A: The constitution's English rule covers ragpack's tracked files, not pack content; FR-013 of feature 001 said pack content is English and the manifest records the language. This feature amends FR-013: the default stays `en`; `language` in `ragpack.toml` changes it and the briefs ask writers to use it.
- Q: How do steering texts reach the own model without changing `llm.py`? → A: Steering is applied in `pack.brief`, which both the scan's pending briefs and the own-model prompt use; `llm.py` only passes the pack to `brief` and gives extra pages a default file selection.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Agents discover the pack through files they already read (Priority: P1)

A developer applies a write-back patch. Claude Code, Codex, Cursor and other agents that read `AGENTS.md`, `CLAUDE.md`, skills or rule files find a concise guide to the repository, a skill that points to the documents, and one rule file per module scoped to that module's paths. With `--root-pointer`, the repository's own root `AGENTS.md` (or `CLAUDE.md`) gains one line that points to the guide.

**Why this priority**: Knowledge that agents never open has no value; discovery comes first.

**Independent Test**: Scan the sample repository, write two documents, write back; the patch adds `AGENTS.md` (under 200 lines), `CLAUDE.md` importing it, `SKILL.md` with valid frontmatter and references, and a rule file per module; no path is outside `ragpack/.ai-context/` unless `--root-pointer` is given, and then exactly one line is added to one root file.

**Acceptance Scenarios**:

1. **Given** a pack with written documents, **When** write-back runs, **Then** `ragpack/.ai-context/AGENTS.md` has fewer than 200 lines and lists the documents with their token counts, the modules, the security summary and the steering focus.
2. **Given** the same pack, **When** write-back runs, **Then** `CLAUDE.md` contains `@AGENTS.md`, `SKILL.md` has `name` and `description` frontmatter and a references section linking every written document, and `rules/<module>.md` exists per module with path globs.
3. **Given** no `--root-pointer`, **When** write-back runs, **Then** every patch path starts with `ragpack/.ai-context/`.
4. **Given** `--root-pointer` and a root `AGENTS.md`, **When** write-back runs, **Then** the patch adds exactly one line to it; with only a `CLAUDE.md`, the line is an `@` import added to it; with neither, a new `AGENTS.md` holds the line; when the line is present, the root file is not in the patch.

---

### User Story 2 - Agents know what content costs before reading it (Priority: P1)

An agent with a limited context window sees token counts for every document, chunk and `llms.txt` entry, and asks `query` or `read_file` for at most N tokens.

**Why this priority**: Without budgets, agents either over-read and lose context or under-read and miss facts.

**Independent Test**: Scan and index without assets: every document frontmatter, chunk and `llms.txt` entry has a token count; `query(max_tokens=50)` and `read_file(max_tokens=30)` return results whose counted tokens fit the budget.

**Acceptance Scenarios**:

1. **Given** a written document, **When** it is saved, **Then** its frontmatter has `tokens` (integer) and each of its chunks has `tokens`.
2. **Given** an indexed pack, **When** `llms.txt` is written, **Then** each document link shows its token count and the file states the total of `llms-full.txt`.
3. **Given** `max_tokens`, **When** `query` runs, **Then** the sum of hit tokens is at most `max_tokens`; a first hit larger than the budget is truncated and flagged.
4. **Given** `max_tokens`, **When** `read_file` runs, **Then** it returns whole lines within the budget and a note with the next start line when lines remain.
5. **Given** the bundled tokenizer file, **When** tokens are counted, **Then** the tokenizer is used and the manifest names it; without it, the estimate is used and named.

---

### User Story 3 - Security tools consume the findings (Priority: P2)

A team uploads `findings.sarif` to code scanning and feeds `sbom.cdx.json` to dependency tooling.

**Why this priority**: Reuses findings ragpack already has; valuable but not needed for agents to read the pack.

**Independent Test**: Scan with mocked scanner output: `findings.sarif` has version 2.1.0, one run per tool that ran, results with rule, level, location and `partialFingerprints`, and no snippet or secret value; a second scan after inserting lines above a finding yields the same fingerprints. With mocked osv-scanner CycloneDX output, `sbom.cdx.json` is written; without osv-scanner, the manifest lists `sbom` as skipped with the reason.

**Acceptance Scenarios**:

1. **Given** findings from gitleaks and semgrep, **When** the scan finishes, **Then** `findings.sarif` holds a run for each tool that ran with its results, and no object has a `snippet` or the secret value.
2. **Given** a rescan after lines are inserted above a finding, **When** SARIF is written again, **Then** `partialFingerprints` are unchanged while `startLine` moved.
3. **Given** osv-scanner is installed and the profile includes it, **When** the scan finishes, **Then** `sbom.cdx.json` holds the CycloneDX document, with absolute paths scrubbed and secrets redacted.
4. **Given** osv-scanner is missing, **When** the scan finishes, **Then** `skipped_checks` contains `sbom` with the reason.

---

### User Story 4 - Repository owners steer what ragpack writes (Priority: P2)

A maintainer commits `ragpack.toml` with a focus, instructions, an extra "Data model" page and `language = "vi"`. Agents and the own model see the steering in each brief; the extra page appears as a pending document; mistakes in the file are reported, not fatal.

**Why this priority**: Improves relevance; packs are still useful without it.

**Independent Test**: Scan a repository with `ragpack.toml`: pending briefs contain the focus, instructions and language; `pages/data-model` is pending with its brief; an unknown key and a wrong type produce warnings in the scan result; invalid TOML produces a warning and a normal scan.

**Acceptance Scenarios**:

1. **Given** `focus` and `instructions`, **When** the scan returns pending documents, **Then** every brief includes them, and the own-model prompt uses the same brief.
2. **Given** a `[[pages]]` entry, **When** the scan runs, **Then** a `pages/<id>` document is pending with the page brief, and `write_doc` accepts it.
3. **Given** `language = "vi"`, **When** the scan runs, **Then** the manifest and chunks record `vi` and briefs ask for that language.
4. **Given** an unknown key, a wrong type or invalid TOML, **When** the scan runs, **Then** `steering_warnings` lists each problem and the scan succeeds.
5. **Given** a secret in `instructions`, **When** briefs are produced, **Then** the secret is redacted.

### Edge Cases

- A module name with characters invalid in file names: the rule file name is slugged as for module documents.
- More modules than fit in 200 lines of `AGENTS.md`: the list is cut and ends with "and N more".
- A root `AGENTS.md` without a trailing newline: the patch keeps its content and adds the line.
- A document written before format 1.2 (no `tokens` in frontmatter): counted on the fly where needed; the pack still loads.
- `max_tokens` of 0 or negative: rejected with a user error.
- `max_tokens` on `read_file` smaller than the first line: the first line is returned truncated with the note.
- SARIF for a finding without a line (dependency): the location has no region.
- osv-scanner exits 128 (no package sources) or lists no components (also what it does when its offline database is missing): SBOM skipped with that reason, never an empty SBOM.
- Extra page `id` with invalid characters or a duplicate: slugged; duplicates reported and dropped; at most 10 pages.

## Requirements *(mandatory)*

### Functional Requirements

Agent files (US1)

- **FR-001**: Write-back MUST add `ragpack/.ai-context/AGENTS.md` generated from the pack, under 200 lines: repository summary, steering focus and instructions, how to use the pack, a document map with token counts, modules with links to their rule files, and the security summary.
- **FR-002**: Write-back MUST add `ragpack/.ai-context/CLAUDE.md` that imports `AGENTS.md` (`@AGENTS.md`).
- **FR-003**: Write-back MUST add `ragpack/.ai-context/SKILL.md` with YAML frontmatter `name` (lowercase, hyphens, at most 64 characters) and `description` (at most 1024 characters), a body that says when to use the skill, and a references section linking each written document.
- **FR-004**: Write-back MUST add one rule file per module, `ragpack/.ai-context/rules/<module>.md`, with YAML frontmatter `description`, `globs` and `paths` scoped to the module's files, and a body with the module summary and a link to its document.
- **FR-005**: An opt-in `--root-pointer` (CLI) / `root_pointer` (MCP) MUST add exactly one line pointing to `ragpack/.ai-context/AGENTS.md` to the repository-root `AGENTS.md`, else `CLAUDE.md` (as an `@` import), else a new `AGENTS.md`; nothing when the line exists. Without it, every patch path MUST stay under `ragpack/.ai-context/`. This amends FR-012 of feature 001.
- **FR-006**: Every generated file and patch line MUST pass secret redaction and local-path scrubbing.

Token budgets (US2)

- **FR-007**: Token counts MUST use the bundled embedding model's `tokenizer.json` when present, else a deterministic estimate (`ceil(characters / 4)`); the manifest MUST record which (`tokenizer`).
- **FR-008**: Document frontmatter MUST carry `tokens` (the body), and each chunk MUST carry `tokens` (its text).
- **FR-009**: `llms.txt` MUST show each document's token count and the total tokens of `llms-full.txt`.
- **FR-010**: `query` (CLI `--max-tokens`, MCP `max_tokens`) MUST return hits whose summed tokens are at most the budget; a first hit over budget is truncated and flagged `truncated: true`.
- **FR-011**: `read_file` (MCP `max_tokens`) MUST return whole lines within the budget, plus a note naming the next start line when more lines remain.

Exports (US3)

- **FR-012**: Each scan MUST write `findings.sarif` (SARIF 2.1.0) with one run per tool that ran, rules, results with `ruleId`, `level`, `message`, a location (`artifactLocation.uri` relative to `%SRCROOT%`, `region` when a line is known) and `partialFingerprints` that do not depend on line numbers or content. It MUST NOT contain snippets, line text or secret values.
- **FR-013**: When the profile includes osv-scanner and it is installed, each scan MUST write `sbom.cdx.json` (CycloneDX 1.5 from osv-scanner, offline), scrubbed of local paths and secrets; otherwise `skipped_checks` MUST list `sbom` with the reason.

Steering (US4)

- **FR-014**: A `ragpack.toml` at the repository root MUST be read with the standard library (`tomllib`): `focus`, `instructions`, `language`, `[[pages]]` (`id`, `title`, `brief`). Unknown keys, wrong types, invalid values and invalid TOML MUST be reported as `steering_warnings` in the scan result and MUST NOT stop the scan.
- **FR-015**: Steering text MUST be redacted and scrubbed before it is stored or shown, and MUST be appended to every brief (pending documents in the scan result and the own-model prompt).
- **FR-016**: Each page MUST become a document `pages/<id>` with the page brief; `language` MUST set the manifest and chunk language (default `en`), amending FR-013 of feature 001.

Format

- **FR-017**: The pack format version MUST become `1.2`, documented in `docs/pack-format.md` (`tokens`, `tokenizer`, `findings.sarif`, `sbom.cdx.json`, `steering.json`, `pages/` documents). Packs written as 1.0 or 1.1 MUST still load.

### Key Entities

- **Steering**: the parsed `ragpack.toml` (focus, instructions, language, pages) plus warnings; stored as `steering.json` in the pack.
- **Agent files**: generated `AGENTS.md`, `CLAUDE.md`, `SKILL.md`, `rules/<module>.md`; exist only in the write-back patch.
- **SARIF log**: `findings.sarif`, one run per tool.
- **SBOM**: `sbom.cdx.json`, CycloneDX 1.5.
- **Token count**: integer `tokens` on documents and chunks; `tokenizer` in the manifest.

## Non-Functional Requirements

- **NFR-001 (Local-first)**: No new runtime dependency; the tokenizer and osv-scanner are bundled assets; nothing is downloaded.
- **NFR-002 (Security)**: No generated file, export or patch contains a secret value, code snippet in SARIF, or absolute local path.
- **NFR-003 (Reproducibility)**: The same revision and steering produce the same agent files, SARIF fingerprints and token counts (with the same tokenizer).
- **NFR-004 (Simplicity)**: New logic in new modules; functions at or under 50 lines; additive edits to shared modules.

## Non-Goals

- Writing into `.claude/skills/`, `.cursor/rules/` or other tool folders (users copy or link them).
- SPDX output, SBOM vulnerability enrichment, uploading SARIF anywhere.
- Translating ragpack's own fixed documents (tree, security) into the steering language.
- A tokenizer per target model; one bundled tokenizer is the reference count.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For the sample repository, write-back produces all four agent file kinds; `AGENTS.md` < 200 lines; zero patch paths outside `ragpack/.ai-context/` without `--root-pointer`, exactly one added root line with it.
- **SC-002**: 100% of documents, chunks and `llms.txt` entries carry token counts; budgeted `query` and `read_file` results never exceed the budget.
- **SC-003**: `findings.sarif` passes the structural check (version, runs, tool driver, results, locations, fingerprints) and contains zero snippets and zero secret values; fingerprints are identical across a rescan that only shifts lines.
- **SC-004**: Every invalid `ragpack.toml` case in the tests produces a warning and a completed scan.
- **SC-005**: The full test suite passes offline without assets.

## Acceptance Criteria

- [x] AC-1: Write-back adds AGENTS.md (< 200 lines), CLAUDE.md importing it, SKILL.md with frontmatter and references, and rule files per module (FR-001–FR-004).
- [x] AC-2: `--root-pointer` adds one line to the right root file and nothing else outside `ragpack/.ai-context/`; default write-back writes nothing outside it (FR-005).
- [x] AC-3: A secret placed in a document, steering text and finding message is absent from every generated file and the patch (FR-006, FR-015).
- [x] AC-4: Tokens in frontmatter, chunks and llms.txt; manifest `tokenizer`; tokenizer used when present, estimate otherwise (FR-007–FR-009).
- [x] AC-5: `query` and `read_file` respect `max_tokens` (FR-010, FR-011).
- [x] AC-6: SARIF 2.1.0 structure, one run per tool, no snippets or secrets, stable fingerprints (FR-012).
- [x] AC-7: SBOM written from mocked osv-scanner output, scrubbed; skipped with reason when missing (FR-013).
- [x] AC-8: Steering focus/instructions/language in briefs and the own-model prompt; pages pending; warnings not fatal (FR-014–FR-016).
- [x] AC-9: Format 1.2 documented; 1.1 packs still load (FR-017).

## Assumptions

- Agents that read `AGENTS.md` follow its links; Claude Code resolves `@` imports relative to the importing file.
- The bge tokenizer approximates the token use of current agent models closely enough to budget (counts differ by model; the number is a guide, not a guarantee).
- osv-scanner 2.2.3 supports `--format cyclonedx-1-5` and `--offline` (checked with `osv-scanner scan source --help`).
