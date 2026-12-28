# Feature Specification: Quick fixes after a repository review

**Feature Branch**: `014-quick-fixes`

**Created**: 2026-12-28

**Status**: Implemented on 2026-12-28 (approved by the user the same day)

**Input**: User description: "Your review is good, add it to the plan"; pack layout: "Keep the layout, clean up the content".

## Executive Summary

A review with measurements found places where ragpack loses data, reports a wrong state or repeats work. A rescan after a one-file change took 22 seconds, 20 of them in osv-scanner. This feature fixes those problems and cleans up the content of a pack. The folder layout of a pack stays as it is.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Nothing is lost and the state is right (Priority: P1)

The list says "changed" when the code changed, written documents survive a moved repository, and finished vectors survive a scan that ran out of time.

**Why this priority**: AI documents cost the user's quota, and a wrong "Up to date" makes the user trust an old pack.

**Independent Test**: Reproduce each case below on a sample repository.

**Acceptance Scenarios**:

1. **Given** a file with uncommitted changes was scanned, **When** the same file is edited again, **Then** the repository is shown as changed.
2. **Given** a repository was moved, **When** the user chooses Locate and its new folder, **Then** the pack and its written documents belong to the new folder.
3. **Given** the user picks a folder of another repository, **When** Locate runs, **Then** it is refused and the pack is unchanged.
4. **Given** the time budget ends while vectors are created, **When** the user searches, **Then** the finished vectors are used, and the next scan creates only the missing ones.

---

### User Story 2 - A fast rescan (Priority: P1)

A rescan after a source edit takes seconds.

**Why this priority**: Rescanning is the most frequent action.

**Independent Test**: Scan ragpack, edit one source file, rescan and measure.

**Acceptance Scenarios**:

1. **Given** a first scan, **When** it runs, **Then** osv-scanner starts once and gives both the vulnerabilities and the SBOM.
2. **Given** only source code or Markdown changed, **When** the user rescans, **Then** osv-scanner does not start and its earlier results are kept.
3. **Given** any other file, the vulnerability database or the scanner changed, or the last run failed, **When** the user rescans, **Then** osv-scanner runs.

---

### User Story 3 - Documents are safe to read in the app (Priority: P1)

A link in a document never replaces the app.

**Why this priority**: Today one click on a link makes the app disappear until it is restarted.

**Independent Test**: Open a document with a web link, a relative link, a `javascript:` link and raw HTML.

**Acceptance Scenarios**:

1. **Given** a web link, **When** it is clicked, **Then** the browser opens it and the app stays.
2. **Given** a relative link to a scanned file, **When** it is clicked, **Then** it opens like a citation.
3. **Given** any other link, **When** it is clicked, **Then** nothing happens.
4. **Given** raw HTML in a document, **When** it is shown, **Then** it appears as text.

---

### User Story 4 - A clean pack for agents and writers (Priority: P2)

Prompts and pack files hold what a reader needs, and the code map is right.

**Why this priority**: Lock files were 40% of the prompt for one module, and an agent cannot tell from `llms.txt` which document to open.

**Independent Test**: Scan ragpack and check the files listed in FR-007 and FR-012 to FR-017.

### Edge Cases

- No commit, or a repository that is not reachable by git: Locate cannot prove that it is the same repository and refuses.
- A pack already exists for the new folder: Locate refuses and overwrites nothing.
- A document is being written while Locate runs: refused, as for deletion.
- Lock files larger than the scan's file limit still count as changed files for osv-scanner.
- A search in a pack with vectors of the former model uses keywords only until the next scan or index build.
- A repository whose module holds only generated or data files: the prompt names them as left out.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A scan MUST start osv-scanner at most once. Vulnerabilities and `sbom.cdx.json` MUST come from that run.
- **FR-002**: A rescan MUST keep the earlier osv-scanner results when nothing they depend on changed: the scanner, its database, and every listed file except source code and Markdown, files skipped for their size included. In doubt it MUST run. A failed or skipped run MUST NOT be reused.
- **FR-003**: The repository state MUST change with the content of tracked files and with the size or modification time of untracked files, not only with their names.
- **FR-004**: Vectors finished before the time budget ends MUST be kept and used. The manifest MUST still say that vector search is incomplete.
- **FR-005**: `ragpack repos --move OLD NEW`, used by Locate, MUST move a pack to a new repository folder with its documents. It MUST refuse when the scanned commit is not in the new folder or a pack for it exists.
- **FR-006**: Links in documents MUST behave as in User Story 3, without a new app permission.
- **FR-007**: The code map MUST mark generated files (lock files, minified files, source maps, `*.generated.*`) and data files (CSV, TSV, JSONL; JSON, XML and SQL over 50 KB). Prompts MUST leave out their content and name them. They stay in the code map and tree. A YAML file in `.github/workflows` is configuration, not a test.
- **FR-008**: The bundled embedding model MUST be INT8, created at build time. The manifest MUST name it differently from the former model, and vectors of different models MUST NOT be mixed.
- **FR-009**: The test suite MUST be able to run in parallel.
- **FR-010**: The default API model MUST be `claude-opus-5-6` with an output limit of 64,000 tokens. The docs MUST say that it needs 30-day data retention and name `claude-opus-5-5` for users with zero data retention.
- **FR-011**: The "Current state" of `CLAUDE.md` MUST point to `specs/` instead of listing features.
- **FR-012**: `llms-full.txt` MUST hold the written documents without `tree` and `security`. `llms.txt` MUST still link to both. *(Amends the content of `llms-full.txt` in feature 001.)*
- **FR-013**: `llms.txt` MUST describe each document in one sentence taken from the document, without a model call.
- **FR-014**: The index MUST NOT hold chunks that are only a heading.
- **FR-015**: `steering.json` MUST exist only when `ragpack.toml` gave configuration or warnings.
- **FR-016**: A Python file MUST count as an entry point only when a line starts with `if __name__ == "__main__"`, or by its name as today.
- **FR-017**: A module MUST have `has_tests: true` also when a test file elsewhere imports it.
- **FR-018**: The pack format becomes 1.6. Packs of 1.5 MUST still open, search, copy and write back.

### Non-Functional Requirements

- **NFR-001**: No new run-time dependency. New for development only: `pytest-xdist`. New for the asset build only: `onnx`.
- **NFR-002**: Nothing is downloaded at run time.

## Non-Goals

- Subfolders in the pack. The user chose to keep the layout.
- Deleting the empty `.lock` files: removing one while another process waits could let two processes write. Copies and write-back already leave them out.
- A background process for the app, and shorter tree or findings output. Both come after feature 013.

## Acceptance Criteria

- [x] AC-1: Scanning ragpack starts osv-scanner once. Vulnerabilities and SBOM packages (name, version, purl) equal those of the former two runs.
- [x] AC-2: A rescan of ragpack after one source edit takes under 5 seconds on the machine that measured 22. A changed lock file, database or scanner starts osv-scanner again.
- [x] AC-3: Editing an already modified file again shows "changed".
- [x] AC-4: After a scan that ran out of time, search uses the finished vectors and the next scan creates only the missing ones.
- [x] AC-5: Locate keeps written documents. A wrong folder is refused and changes nothing.
- [x] AC-6: Web links, relative links, other links and raw HTML behave as in User Story 3 in the real app.
- [x] AC-7: The benchmark is not below Recall@1 0.736 and MRR 0.903.
- [x] AC-8: The prompt for `modules/app` holds no lock file content and names the files left out.
- [x] AC-9: A 1.5 pack opens, searches, copies and writes back.
- [x] AC-10: The full test suite passes serially and in parallel.
