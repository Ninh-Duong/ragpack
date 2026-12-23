# Feature Specification: Harden the ragpack core

**Feature Branch**: `003-hardening`

**Created**: 2026-12-23

**Status**: Draft

**Input**: User description: "Harden the ragpack core. (1) No secret ever reaches a pack, an agent or a model: redact whole PEM private-key blocks, honor gitleaks EndLine ranges, add built-in patterns for unquoted secret assignments, URL credentials, Stripe, Google, JWT, npm and Azure keys, and redact document bodies written by agents. (2) Citation checking without false errors on version-like brackets such as [3.11], and uncited table rows labeled inferred. (3) Consistent packs under parallel agents and rescans: atomic, locked manifest and registry writes; a status field on chunks so stale content is flagged in query results; documents marked stale when files are added to or removed from what they cover. (4) Complete documents from the own model: Claude streaming with a max_tokens stop check; an Ollama context window sized to the prompt. (5) A lean, guarded codebase: dependency lower bounds that match the code, CI running ruff and pytest on Windows and Ubuntu, tests that skip cleanly when an optional parser is missing, and the ponytail audit cuts (duplicate CLI list command, MCP profiles tool folded into scan, single-caller wrappers, dead code)."

## Executive Summary

ragpack promises that a pack contains no secrets (Constitution III), that every claim is cited or labeled inferred (Constitution IV), and that agents can rely on what it returns. A review of feature 001 found gaps in each promise: the body of a multi-line private key survives redaction, common secret shapes are not recognised, honest citations such as `[3.11]` are rejected, parallel agents can lose each other's documents, stale documents are served without a flag, and the own model can save a truncated document. This feature closes those gaps, guards the code base with lint and CI, and removes complexity the audit found unnecessary. The pack format moves from 1.0 to 1.1.

## Clarifications

### Session 2026-12-23 (autonomous)

The user asked for an autonomous run without confirmations; each question was answered with the recommended option.

- Q: Is a whole line redacted, or only the secret value? → A: The whole line, as today (`[REDACTED:<type>]`). It is simpler and never leaves part of a value; the line number keeps citations valid.
- Q: Keep `ragpack list` as an alias for one release? → A: No. ragpack is pre-1.0 (0.1.0) with no published users; remove it now and document `repos`.
- Q: What ceiling and estimate size the Ollama context window? → A: Estimate prompt tokens as characters ÷ 3, add 4,096 tokens for the answer, round up to a multiple of 1,024, with a minimum of 8,192 and a ceiling of 32,768.
- Q: Retry when Claude stops at the token limit? → A: No retry; the same prompt would truncate again. Report the failure and save nothing.
- Q: How long does a writer wait for the manifest or registry lock? → A: Up to 10 seconds, then fail with an error that names the locked file; nothing is overwritten.
- Q: How are 1.0 packs read under format 1.1? → A: A chunk without `status` is read as `current`; a finding without `end_line` is treated as a single line. No migration step.
- Q: Does an unquoted assignment need a minimum value length? → A: Yes, 8 characters, matching the quoted rule, so `password: none` or `token: TODO` stay readable.
- Q: (review) Which unquoted values are not secrets? → A: references (variables, templates, environment lookups, calls, attribute paths, subscripts and type annotations), numbers and plain lowercase words; everything else of 8+ characters is redacted. A lowercase-letters-only password is a documented gap.
- Q: Which files does a module document cover for staleness? → A: Every file whose code-map module equals the document's module; overview-type documents keep their current coverage (all files they cite).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - No secret leaves the machine through ragpack (Priority: P1)

A developer scans a repository that contains a private key pasted into a source file, an unquoted password in a config file, a database URL with credentials, and Stripe and Google keys. An agent then reads files, queries the pack and writes back docs. No secret value appears anywhere: not in the pack folder, not in MCP output, not in the write-back patch, not in a prompt sent to the own model.

**Why this priority**: A leaked credential is the one failure that cannot be undone. It breaks Constitution III.

**Independent Test**: Scan a fixture repository containing each secret shape; search the pack folder, `read_file`/`query` output and the write-back patch for every secret value; none is found. Values that only look like assignments (`$VAR`, `os.environ[...]`, `process.env.X`, `{{ template }}`) stay readable.

**Acceptance Scenarios**:

1. **Given** a `.py` file containing a full PEM private-key block, **When** the repository is scanned and an agent calls `read_file` on it, **Then** every line from `BEGIN` to `END` is replaced by a redaction marker.
2. **Given** a gitleaks finding that spans lines 10–14, **When** the pack is built, **Then** lines 10–14 are all redacted, not only line 10.
3. **Given** `password: hunter2hunter2`, `postgres://admin:S3cretPass@db/app`, `export API_KEY=abcd1234efgh5678`, a Stripe live key, a Google API key, a JWT, an npm token and an Azure storage key, **When** they are redacted, **Then** no value survives.
4. **Given** `password = os.environ["DB_PASSWORD"]` or `token: ${TOKEN}`, **When** redacted, **Then** the line is unchanged.
5. **Given** an agent calls `write_doc` with a body that contains a secret, **When** the document is saved, **Then** the stored body has the secret redacted.

---

### User Story 2 - Honest citations are accepted, uncited claims are labeled (Priority: P1)

An agent writes a document that mentions "Python [3.11]" or "release [v1.0]" alongside real citations. The document is accepted. A table row that states a fact without a citation is labeled inferred, like any other uncited claim.

**Why this priority**: False rejections teach agents to stop citing; unlabeled table rows break Constitution IV.

**Independent Test**: Call `write_doc` with version-like brackets and an uncited table row; it returns `ok`, and the stored table row carries the inferred label.

**Acceptance Scenarios**:

1. **Given** a body containing `[3.11]`, `[v1.0]` and `[2.0.1]`, **When** `write_doc` runs, **Then** no citation error is reported for them.
2. **Given** a body citing `[src/missing.py:1-3]` or `[missing.toml]`, **When** `write_doc` runs, **Then** a citation error is still reported.
3. **Given** a table data row with no citation, **When** the document is saved, **Then** the row is labeled inferred; the header and separator rows are not.

---

### User Story 3 - Packs stay consistent under parallel agents and rescans (Priority: P2)

Several agents (or one agent using parallel tool calls) write documents at the same time while a rescan may also run. Every document they write is kept. After a file is added to or removed from a module, the documents that cover it are marked stale, and query results say which hits come from stale content.

**Why this priority**: Lost work and silently stale answers erode trust, but no data leaks.

**Independent Test**: Run 8 concurrent `write_doc` calls 20 times; all 8 documents are in the manifest every time. Add a file to a module and rescan; the module document becomes stale and its query hits carry the stale status.

**Acceptance Scenarios**:

1. **Given** 8 concurrent `write_doc` calls, **When** they finish, **Then** the manifest lists all 8 documents and is valid JSON.
2. **Given** a process stops mid-write, **When** the manifest is read again, **Then** it is either the old or the new version, never a partial file.
3. **Given** a written module document, **When** a new file is added under that module and the repository is rescanned, **Then** the document is marked stale.
4. **Given** a stale document in the index, **When** an agent queries, **Then** each hit from it carries `status: "stale"`.

---

### User Story 4 - The own model never saves a truncated document (Priority: P2)

A user who configured Claude or Ollama runs `ragpack generate`. A long answer is streamed to completion; if the model stops because it hit its output limit, the document is not saved and the user is told. Ollama receives a context window large enough for the prompt instead of its small default.

**Why this priority**: A truncated document looks complete and misleads agents; the own model is optional, so this ranks below P1.

**Independent Test**: With a mocked Claude client that reports `stop_reason = "max_tokens"`, `generate` reports an error and saves nothing; the mocked Ollama request carries a context size at least as large as the prompt estimate.

**Acceptance Scenarios**:

1. **Given** Claude returns a response stopped at the token limit, **When** `generate` runs, **Then** the document is not saved and the error names the cause.
2. **Given** a 15k-token prompt, **When** Ollama is called, **Then** the request asks for a context window that holds the prompt and the answer, up to a documented ceiling.
3. **Given** the model returns invalid JSON to `eval`, **When** evaluation runs, **Then** a clear error is reported instead of a crash.

---

### User Story 5 - A lean, guarded code base (Priority: P3)

A contributor clones the repository: installing with the declared dependency bounds gives a working ragpack, lint and tests run on every push on Windows and Ubuntu, tests skip (not fail) when an optional parser is missing, and the duplicate or dead code the audit found is gone.

**Why this priority**: Prevents regressions of everything above; no user-visible behaviour except fewer duplicate commands.

**Independent Test**: CI runs ruff and pytest on both systems and passes; a test run without the Python parser reports skips, not failures; `ragpack list` and the MCP `profiles` tool are gone and their documentation is updated.

**Acceptance Scenarios**:

1. **Given** a push to any branch, **When** CI runs, **Then** ruff and pytest run on Windows and Ubuntu.
2. **Given** a machine without the Python tree-sitter parser, **When** tests run, **Then** the parser-dependent tests are skipped.
3. **Given** the code base after this feature, **When** lines in `src/ragpack/` are counted, **Then** there are fewer than before, with all tests passing.

### Edge Cases

- A PEM block with no `END` line: redact from `BEGIN` through the following key-material lines (base64, headers, blanks); the first other line ends the block, so code or prose that merely mentions a header stays readable.
- A secret pattern inside a URL that has no password (`https://user@host`): not redacted.
- Brackets that are Markdown links (`[text](url)`) or task boxes (`[x]`): never treated as citations.
- A citation to a dotted name without slash, such as `[setup.cfg]`: still checked, because the extension starts with a letter.
- Two scans of the same repository at once: the registry and manifest stay valid JSON.
- A file is removed from a module: the module document is marked stale, like an added file.
- Ollama prompt larger than the ceiling: the request uses the ceiling and the context is cut to fit, as today.
- A scanner reports no end line: the start line alone is redacted.

## Requirements *(mandatory)*

### Functional Requirements

Secrets (US1)

- **FR-001**: Redaction MUST replace every line of a PEM or PGP private-key block, from the `BEGIN … PRIVATE KEY` line to the matching `END` line (without an `END`, through the key-material lines that follow).
- **FR-002**: When a scanner reports a line range for a secret, every line in the range MUST be redacted; findings MUST record the end line.
- **FR-003**: Built-in redaction MUST cover unquoted secret assignments (password, secret, token, api key and similar names, with `=` or `:`), credentials in URLs (`scheme://user:password@`), Stripe secret and restricted keys, Google API keys, JWTs, npm tokens and Azure storage account keys, in addition to the existing patterns.
- **FR-004**: Redaction MUST NOT change lines whose assigned value is a reference rather than a literal: shell variables (`$VAR`, `${VAR}`), environment lookups (`os.environ`, `os.getenv`, `process.env`), and template placeholders (`{{ … }}`).
- **FR-005**: `write_doc` MUST redact the document body before storing it.

Citations (US2)

- **FR-006**: The citation checker MUST report an error only for bracketed text that looks like a file reference: it contains `/`, or it ends with a file extension that starts with a letter. Version-like text such as `3.11`, `v1.0` or `2.0.1` MUST NOT be checked.
- **FR-007**: A table data row that contains no citation MUST be labeled inferred; table header and separator rows MUST NOT be labeled.

Consistency (US3)

- **FR-008**: Writes of the manifest, the registry and other pack JSON files MUST be atomic (write a temporary file, then replace).
- **FR-009**: Read-modify-write updates of the manifest and the registry MUST be serialised, within a process and across processes, so that no concurrent update is lost.
- **FR-010**: Each chunk MUST carry a `status` (`current` or `stale`), and query results MUST include it.
- **FR-011**: A document MUST become stale when a file it covers is changed, added or removed; a module document covers every file in its module.

Own model (US4)

- **FR-012**: Claude requests MUST be streamed, and a response that stopped because of the output-token limit MUST be treated as a failure: nothing is saved and the error names the cause.
- **FR-013**: Ollama requests MUST set a context window sized to the prompt plus the expected answer, capped at a documented ceiling.
- **FR-014**: Model-based evaluation MUST report a clear error when the model reply is not the expected JSON.

Code base (US5)

- **FR-015**: Declared dependency lower bounds MUST be versions whose API the code uses (MCP SDK 2.x, tree-sitter-language-pack 2.x), and every directly imported package (numpy) MUST be declared.
- **FR-016**: CI MUST run lint (ruff) and the test suite on Windows and Ubuntu for every push and pull request.
- **FR-017**: Tests that need an optional parser MUST be skipped, not failed, when it is missing.
- **FR-018**: The CLI `list` command (duplicate of `repos`) and the MCP `profiles` tool (a constant, now described in the `scan` tool) MUST be removed, with docs and contracts updated.
- **FR-019**: The audit's single-caller wrappers, duplicate code and dead branches MUST be removed without changing behaviour: pack listing moves next to the registry; the desktop sidecar's two run helpers become one; the version script uses one file/pattern list; the scan time budget class becomes a start time; one helper reads a pack's repository root; client connect/disconnect become one function; documents are read once when building `llms.txt` and in `show`; one timestamp helper; every document path comes from one helper; write-back writes the agent guide once and `CLAUDE.md` imports it; the unreachable build-role branch in the code map is removed; tests import normally.
- **FR-020**: The pack format version MUST become `1.1`, documented in `docs/pack-format.md` (chunk `status`, finding `end_line`). Packs written as 1.0 MUST still load.

### Key Entities

- **Finding**: a security result reported by location and type; gains `end_line` (integer or null).
- **Chunk**: a retrievable unit of a document or file summary; gains `status` (`current` | `stale`).
- **Manifest**: pack metadata including documents and their stale flags; now written atomically under a lock.
- **Registry**: the list of known packs; now written atomically under a lock.

## Non-Functional Requirements

- **NFR-001 (Security)**: Redaction runs before any content reaches a pack file, an agent or a model; patterns err towards redacting literal values.
- **NFR-002 (Local-first)**: No new runtime dependency; lint tools are development-only.
- **NFR-003 (Performance)**: Redaction and locking add no more than 10% to the time of a `quick` scan of the sample repository.
- **NFR-004 (Platform)**: Locking works on Windows and POSIX with the standard library only.
- **NFR-005 (Simplicity)**: Functions stay at or under 50 lines (Constitution V).

## Non-Goals

- Incremental scanning, caching and query speed (feature 004).
- Writing to the target repository root, AGENTS.md/SKILL.md outputs, SARIF or token budgets (feature 005).
- Benchmarks, freshness per symbol, dropping vector search (feature 006).
- Detecting personal data (names, emails) beyond the listed secret shapes.
- Wiring the desktop app settings to the scan (feature 002 follow-up).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Zero secret values from the fixture set (including PEM bodies) appear in the pack folder, MCP output or the write-back patch.
- **SC-002**: Zero citation errors for version-like brackets in the fixture documents, while every missing-file citation is still reported.
- **SC-003**: 100% of documents are kept after 8 parallel `write_doc` calls, over 20 repetitions.
- **SC-004**: CI passes on Windows and Ubuntu.
- **SC-005**: The audit cuts (FR-018, FR-019) reduce the lines of the files they touch, with all tests passing. *(Amended 2026-12-23: the original wording, fewer lines in all of `src/ragpack/`, cannot hold once FR-001–FR-014 add locking, staleness and redaction code; see Convergence in tasks.md.)*

## Acceptance Criteria

- [ ] AC-1: A fixture with a PEM block in a `.py` file yields a pack and `read_file` output without any key line (FR-001).
- [ ] AC-2: A multi-line gitleaks finding redacts every line of its range (FR-002).
- [ ] AC-3: Each FR-003 secret shape is redacted; each FR-004 reference shape is unchanged (FR-003, FR-004).
- [ ] AC-4: A `write_doc` body with a secret is stored redacted (FR-005).
- [ ] AC-5: `[3.11]`, `[v1.0]`, `[2.0.1]` produce no citation error; `[missing.toml]` and `[src/x.py:1-2]` for missing files do (FR-006).
- [ ] AC-6: Uncited table data rows are labeled inferred; header and separator rows are not (FR-007).
- [ ] AC-7: 8 parallel `write_doc` calls, repeated 20 times, keep all documents; an interrupted write leaves valid JSON (FR-008, FR-009).
- [ ] AC-8: Adding or removing a file in a module marks its document stale; query hits from it have `status: "stale"` (FR-010, FR-011).
- [ ] AC-9: A Claude `max_tokens` stop saves nothing and reports the cause; Ollama requests carry a sized context window; bad eval JSON gives a clear error (FR-012–FR-014).
- [ ] AC-10: `pyproject.toml` bounds match the APIs used and numpy is declared; CI runs ruff and pytest on two systems; parser tests skip without the parser (FR-015–FR-017).
- [ ] AC-11: `ragpack list` and MCP `profiles` are gone; docs and contracts updated; audit cuts done; `src/ragpack/` line count is lower (FR-018, FR-019).
- [ ] AC-12: New packs report format `1.1`; 1.0 packs still load (FR-020).

## Assumptions

- The secret patterns follow the public token formats of each vendor; exact regular expressions are chosen in the plan.
- The Ollama context window sizing is fixed in Clarifications (ceiling 32,768 tokens).
- Agents and users have no scripts depending on `ragpack list` or the MCP `profiles` tool beyond this repository's own docs.
- The audit items referenced in FR-019 are those listed in the approved plan of record for this roadmap.
