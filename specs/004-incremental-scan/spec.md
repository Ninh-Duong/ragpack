# Feature Specification: Incremental scans and fast queries

**Feature Branch**: `004-incremental-scan`

**Created**: 2026-12-23

**Status**: Implemented

**Input**: User description: "Make rescans incremental and queries fast: read each file once per scan; reuse code-map entries and embeddings for unchanged files and chunks keyed by sha256; share one deadline across scanners and stages so a profile's time budget holds; keep gitleaks out of ignored folders; cache BM25 tokens in the long-running MCP server; compact MCP JSON output and paginate get_codemap."

## Executive Summary

A developer rescans a repository after every few edits, and an agent queries the pack many times per session. Today a rescan does all the work of a first scan: each file is read up to four times, every file is parsed again and every chunk is embedded again. The profile time budget is not a real limit: each security scanner gets the whole remaining time, so three scanners can take three budgets. gitleaks walks git-ignored folders such as build outputs, which can cost more than the repository itself. Each MCP query re-tokenizes every chunk, and MCP output is indented JSON that spends agent tokens on whitespace. This feature makes rescans proportional to what changed, makes the budget hold, and makes queries fast in the long-running MCP server.

## Clarifications

### Session 2026-12-23 (autonomous)

The user asked for an autonomous run without confirmations; each question was answered with the recommended option.

- Q: What decides that a file is unchanged? → A: The sha256 of its bytes, compared with the hash in the previous manifest. Modification times are not trusted (checkouts and copies change them).
- Q: When is a previous code-map entry not reused? → A: When the file hash differs, when the previous pack was written by another ragpack version, or when the entry's symbols were skipped because the budget ran out (`parsed: false`).
- Q: What key does embedding reuse use? → A: The sha256 of the chunk text, and only when the previous pack used the same embedding model and its vectors match its chunks one to one.
- Q: What happens to the stages when the budget runs out? → A: Hashing and redaction always finish (packs must never carry secrets). Symbol parsing stops and the files left unparsed are counted; scanners still running are stopped at the deadline; the index stage is skipped; embedding stops between batches and vector search is reported as skipped. Each item is listed in `skipped_checks`.
- Q: How close to the budget must a scan finish? → A: Within 10% of the profile budget (or 1 second, whichever is larger) on the measured sample; mandatory hashing and redaction of the remaining files can exceed it, and this is documented.
- Q: Do security scanners run before or alongside the file pass? → A: Alongside: scanners are separate processes, so they run on a background thread while ragpack reads, hashes, redacts and parses files. Both share the one deadline.
- Q: Which folders does gitleaks skip? → A: The git-ignored directories reported by git, passed to gitleaks as path allowlist entries in a temporary config that extends the default (or the repository's own `.gitleaks.toml`). gitleaks runs from the repository folder so the entries match relative paths only.
- Q: How does the MCP server know a cached query index is out of date? → A: It compares the modification time and size of `chunks.jsonl` and `vectors.npy` with the cached copy; any difference rebuilds the cache entry. At most 8 packs are cached.
- Q: What does compact MCP output mean? → A: JSON without indentation or spaces after separators. Every result is still secret-redacted before it is serialised.
- Q: How is `get_codemap` paginated? → A: `offset` and `limit` (default 200, maximum 1,000) over the modules list or one module's files; the result carries `items`, `total`, `offset` and `next_offset` (null on the last page).
- Q: Is a pack format change needed? → A: Yes, additive: format `1.2` adds `manifest.incremental` (counts of parsed, reused and embedded items) and `parsed: false` on code-map files whose symbols were skipped. 1.0 and 1.1 packs still load and are rescanned as full scans.
- Q: How is a full rescan forced? → A: Delete the pack folder; there is no new CLI flag in this feature (the CLI is being changed by another feature).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A rescan does only the work that changed (Priority: P1)

A developer scans a repository of a few thousand files, edits one file and rescans. The rescan reads each file once to hash it, re-parses only the edited file, and embeds only the chunks whose text changed. The pack is identical to what a full scan would produce.

**Why this priority**: Rescans happen many times a day; their cost decides whether people keep packs fresh.

**Independent Test**: Scan a fixture repository, change one file, rescan; the manifest reports one parsed file and every other file reused; a fake embedder receives only the changed chunks; the code map equals a fresh full scan of the same revision.

**Acceptance Scenarios**:

1. **Given** a scanned repository, **When** one file is changed and the repository is rescanned, **Then** only that file is parsed and `manifest.incremental` reports it as the one parsed file.
2. **Given** an index with embeddings, **When** a rescan changes one file, **Then** only chunks whose text changed are embedded and all others reuse their previous vectors.
3. **Given** a scan, **When** it runs, **Then** each listed file is opened and read once.
4. **Given** a pack written by format 1.1 (or another ragpack version), **When** it is rescanned, **Then** the scan is a full scan and succeeds.

---

### User Story 2 - Each profile keeps its time budget (Priority: P2)

A developer runs a `quick` scan on a large repository with slow scanners. The scan ends within 10% of the profile budget and the summary says what was skipped: scanners stopped at the deadline, files whose symbols were not parsed, the index stage. gitleaks does not spend the budget walking git-ignored build folders.

**Why this priority**: A budget that does not hold makes the profiles meaningless and blocks agents waiting on a scan.

**Independent Test**: With a tiny budget, a fake scanner that would run past the deadline and a slow parser, a scan ends within 10% (or 1 s) of the budget and `skipped_checks` lists the stopped scanner, the unparsed file count and the skipped index; the gitleaks command carries a config that allowlists the ignored folder.

**Acceptance Scenarios**:

1. **Given** three scanners and a budget of B seconds, **When** the scanners are slow, **Then** together they never run past the scan deadline.
2. **Given** a budget that runs out during symbol parsing, **When** the scan ends, **Then** files are still hashed and redacted, the unparsed count is reported, and the next scan parses those files.
3. **Given** a git-ignored folder, **When** gitleaks runs, **Then** it skips that folder.
4. **Given** any profile, **When** the scan ends, **Then** `budget.used` is at most 1.1 × budget (or budget + 1 s).

---

### User Story 3 - Queries answer in under 200 ms (Priority: P2)

An agent connected to the MCP server asks dozens of questions about a large pack. After the first query, each query answers in under 200 ms at the 95th percentile over 20,000 chunks. MCP results are compact JSON, and the code map of a large module comes in pages.

**Why this priority**: Agents query in loops; slow queries and verbose output cost time and tokens on every call.

**Independent Test**: Build a pack of 20,000 chunks and time 100 in-process queries after a warm-up: p95 < 200 ms; results equal the uncached ranking; a changed `chunks.jsonl` is picked up; MCP output has no indentation and stays redacted; `get_codemap` pages are complete and disjoint.

**Acceptance Scenarios**:

1. **Given** a pack of 20,000 chunks, **When** 100 queries run in one process after the first, **Then** the p95 latency is under 200 ms.
2. **Given** a cached pack, **When** `build_index` rewrites its chunks, **Then** the next query uses the new chunks.
3. **Given** any MCP tool result, **When** it is returned, **Then** it is compact JSON and secret-redacted.
4. **Given** a module with more files than the page limit, **When** an agent pages through `get_codemap`, **Then** it receives every file once and `next_offset` is null on the last page.

### Edge Cases

- A file removed since the last scan: its code-map entry and chunks disappear; nothing is reused for it.
- A file renamed without content change: the new path is parsed (entries are keyed by path and hash).
- Two files with identical content: each keeps its own entry; embeddings for identical chunk text are shared.
- The previous `vectors.npy` is missing or does not match the previous chunk count: every chunk is embedded.
- The repository has its own `.gitleaks.toml`: the temporary config extends it instead of the default.
- No ignored folders: gitleaks runs as before (default config).
- Budget already spent when the index stage starts: the old index stays and the stage is listed as skipped.
- `get_codemap` with an offset past the end: an empty page with `next_offset` null.
- The MCP server runs tools on worker threads: the query cache is safe to read from several threads.

## Requirements *(mandatory)*

### Functional Requirements

Incremental scan (US1)

- **FR-001**: A scan MUST read each listed file's bytes once and derive from that one read the hash, binary check, redaction lines, line count and code-map entry.
- **FR-002**: A scan MUST reuse the previous code-map entry of a file whose sha256 is unchanged, unless the previous pack came from another ragpack version or the entry is marked `parsed: false`.
- **FR-003**: Building the index MUST reuse the previous vector of every chunk whose text sha256 matches a previous chunk, when the previous pack used the same embedding model and its vectors align with its chunks; only other chunks are embedded.
- **FR-004**: The manifest MUST report `incremental` counts: files parsed, files reused, chunks embedded, chunks reused.
- **FR-005**: An incremental scan MUST produce the same code map, findings, redactions and chunks as a full scan of the same files.

Time budget (US2)

- **FR-006**: A scan MUST use one deadline (start + profile budget) for all stages and scanners; each scanner MUST get only the time left until that deadline and MUST be skipped when less than one second is left.
- **FR-007**: Security scanners MUST run concurrently with the file pass, under the same deadline.
- **FR-008**: When the deadline passes during the file pass, symbol parsing MUST stop, hashing and redaction MUST continue, and the count of unparsed files MUST be listed in `skipped_checks`.
- **FR-009**: Embedding MUST run in batches and stop between batches when a deadline passes; vector search is then reported as skipped and the computed vectors are not saved as the index.
- **FR-010**: gitleaks MUST skip the repository's git-ignored directories, using a temporary config that extends the default or the repository's own gitleaks config, and MUST run from the repository folder.

Fast queries (US3)

- **FR-011**: The query path MUST cache, per pack, the parsed chunks, their BM25 term statistics and the normalised vectors, and MUST rebuild the cache entry when `chunks.jsonl` or `vectors.npy` changes (modification time or size).
- **FR-012**: Cached queries MUST return the same results as uncached ranking, with the existing result fields (`chunk_id`, `text`, `citations`, `score`, `status`).
- **FR-013**: MCP tool results MUST be compact JSON (no indentation, no spaces after separators) and MUST stay secret-redacted before serialisation.
- **FR-014**: `get_codemap` MUST accept `offset` and `limit` (default 200, maximum 1,000) and return `items`, `total`, `offset` and `next_offset`.
- **FR-015**: The pack format version MUST become `1.2`, documented in `docs/pack-format.md`; packs of format 1.0 and 1.1 MUST still load and rescan.

### Key Entities

- **Manifest**: gains `incremental` `{files_parsed, files_reused, chunks_embedded, chunks_reused}`.
- **Code-map file entry**: gains `parsed: false` when its symbols were skipped by the budget (absent otherwise).
- **Query cache**: in-memory, per pack, keyed by the file stamps of `chunks.jsonl` and `vectors.npy`; never written to disk.

## Non-Functional Requirements

- **NFR-001 (Performance)**: On a synthetic repository of 3,000 files, a rescan after one changed file takes less than half the time of the first scan.
- **NFR-002 (Performance)**: Query p95 < 200 ms over 20,000 chunks in-process, after the first query.
- **NFR-003 (Budget)**: `budget.used` ≤ max(1.1 × budget, budget + 1 s) on the measured sample.
- **NFR-004 (Local-first)**: No new runtime dependency; standard library first (Constitution II, V).
- **NFR-005 (Security)**: No change weakens redaction: MCP output, packs and caches carry no secret values (Constitution III).
- **NFR-006 (Simplicity)**: Functions stay at or under 50 lines.

## Non-Goals

- File-watching or background rescans.
- Change detection from modification times or git diffs instead of hashes.
- Persisting the query cache to disk, or approximate nearest-neighbour indexes.
- New CLI flags (the CLI belongs to another feature in progress).
- Changing which scanners run or their rules.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On the synthetic sample (3,000 files), the rescan after one change parses 1 file and takes less than 50% of the first scan time; before/after timings recorded in research.md.
- **SC-002**: Query p95 < 200 ms over 20,000 chunks (in-process, warm), recorded in research.md before and after.
- **SC-003**: Scans with a tiny budget end within 10% (or 1 s) of it in tests.
- **SC-004**: MCP output for the same result is shorter than the indented output it replaces.

## Acceptance Criteria

- [x] AC-1: Rescan after one change parses exactly that file; others are reused (FR-002, FR-004).
- [x] AC-2: Only changed chunks are embedded on rescan (FR-003).
- [x] AC-3: Each file is read once per scan (FR-001).
- [x] AC-4: Incremental and full scans produce the same code map and chunks; 1.1 packs rescan (FR-005, FR-015).
- [x] AC-5: Scanners share one deadline and run alongside the file pass; a slow scanner is stopped at it (FR-006, FR-007).
- [x] AC-6: Budget exhaustion keeps hashing and redaction, reports unparsed files and skipped stages, and holds the 10% bound (FR-008, FR-009).
- [x] AC-7: gitleaks skips git-ignored folders (FR-010).
- [x] AC-8: Warm query p95 < 200 ms over 20,000 chunks; cache invalidates on rebuild; same results as uncached (FR-011, FR-012).
- [x] AC-9: MCP output is compact and redacted; `get_codemap` pages are complete (FR-013, FR-014).
- [x] AC-10: New packs report format `1.2`; older packs load (FR-015).

## Assumptions

- The Python tree-sitter parser is installed for the measurements; the embedding model is used when bundled assets are present (`RAGPACK_ASSETS`).
- The synthetic sample stands in for a medium open-source repository; no network is used.
