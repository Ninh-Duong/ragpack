# Feature Specification: Pack quality benchmark

**Feature Branch**: `006-pack-benchmark`

**Created**: 2026-12-23

**Status**: Implemented

**Input**: User description: "Make pack quality measurable: a deterministic, offline benchmark of small pinned sample repositories committed under bench/ (or generated deterministically by a script) with fixed questions and expected evidence files, reporting Recall@k, MRR, an Existence Ratio (entities named in written documents that exist in the code map) and the SC-004-style score per release; and, from that benchmark, a decision record on keeping vector search (BM25-only vs hybrid)."

## Executive Summary

The constitution says pack quality is measured, not assumed, and SC-004 of feature 001 sets an 80% baseline "confirmed after the first measurement". Until now nothing measured it: self-evaluation needs a model to write questions and judge answers, so its numbers vary from run to run and cannot be compared between releases. This feature adds a fixed benchmark: three tiny original sample repositories, fixed reference documents and fixed questions with expected evidence files, all committed. One command scans the samples, writes the documents through the normal `write_doc` path, builds the index and reports retrieval metrics for keyword-only and hybrid search. The first measurement feeds a decision record on whether vector search earns its place.

## Clarifications

### Session 2026-12-23 (autonomous)

The user asked for an autonomous run without confirmations; each question was answered with the recommended option.

- Q: Committed sample repositories or generated ones? → A: Committed as plain files under `bench/repos/<name>/`; the benchmark copies each into a temporary folder and makes it a git repository with a fixed author and date. Plain files are easy to read and review; a nested `.git` cannot be committed.
- Q: How is "supported" decided without a model judge? → A: Each question lists answer terms; a question is supported when every term appears (case-insensitive) in the text of the top-k hits. The SC-004-style score counts questions with a citation match **and** a supported answer, as `eval_record` does.
- Q: What is k? → A: 5, as in `eval_check`. Recall is also reported at 1 and 3.
- Q: What counts as an entity for the Existence Ratio? → A: Every inline code span in a written document that looks like a code name (an identifier, a dotted or slashed path); it exists when it equals a symbol name, a file path, a file name, a file stem or a module in the code map. Command lines and spans with spaces are not entities.
- Q: Does retrieval get a `mode` option? → A: No. The benchmark measures keyword-only search by removing the vector file from its temporary pack, so `index.query` runs unchanged in both modes and no shared module changes.
- Q: Are security scanners part of the benchmark? → A: No. Scanner output depends on installed tools and would change the security document between machines; the benchmark scans with no scanner checks (redaction still runs).
- Q: Is vector search removed if it does not help? → A: No. Removing it would amend Constitution Principle II; the decision record gives a recommendation for the user.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A maintainer measures pack quality before a release (Priority: P1)

Before a release, a maintainer runs one command. It prints Recall@1/3/5, MRR, the SC-004-style score and the Existence Ratio for keyword-only and hybrid search, per sample repository and overall. Running it again on the same code and assets prints the same numbers.

**Why this priority**: The constitution's quality gate requires a reported score per release; without it SC-004 is unconfirmed.

**Independent Test**: Run the benchmark twice; the JSON reports are identical apart from timing.

**Acceptance Scenarios**:

1. **Given** the committed benchmark, **When** the maintainer runs it, **Then** a JSON report lists per-repository and overall metrics for `bm25` and `hybrid`.
2. **Given** the embedding model is not installed, **When** the benchmark runs, **Then** `hybrid` is reported as skipped with a reason and `bm25` metrics are still reported.
3. **Given** the same code and assets, **When** the benchmark runs twice, **Then** every metric is equal.

---

### User Story 2 - The project decides whether vector search earns its cost (Priority: P1)

Vector search costs a bundled model (~70 MB), fastembed and numpy, and index time. The maintainer reads a decision record with the measured difference between keyword-only and hybrid search on the benchmark and a recommendation.

**Why this priority**: A dependency kept without evidence breaks Simplicity; one removed without evidence may hurt agents.

**Independent Test**: `specs/006-pack-benchmark/research.md` holds the measured numbers for both modes and a recommendation that names the constitution change it would need.

**Acceptance Scenarios**:

1. **Given** the benchmark ran with the model, **When** the maintainer opens the decision record, **Then** it shows both modes' metrics, the environment and a recommendation.

---

### User Story 3 - Hallucinated names in documents are visible (Priority: P2)

An agent or the own model writes documents that name functions and files. The Existence Ratio shows how many of those names exist in the code map, so a document that invents APIs scores lower.

**Why this priority**: Agents trust names in a pack; invented ones mislead them. It is a cheap, deterministic signal, but secondary to retrieval.

**Independent Test**: A document naming two real symbols and one invented one has an Existence Ratio of 2/3.

**Acceptance Scenarios**:

1. **Given** a pack with written documents, **When** the Existence Ratio is computed, **Then** it equals existing entities ÷ all entities, and lists the missing names.
2. **Given** a document with no entities, **When** the ratio is computed, **Then** it is reported as null, not 0 or 1.

### Edge Cases

- A reference document fails `write_doc` (bad citation after a fixture edit): the benchmark stops with the document id and the citation errors, never reports partial metrics.
- A question's evidence file is not in the scanned files: the benchmark stops and names the question (the fixture is wrong).
- No tree-sitter parser installed: file chunks have no symbols; metrics are still computed and the report records the symbol count so runs are comparable.
- The benchmark is run from an installed app without the `bench/` folder: it fails with a clear message; it is a development tool.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The repository MUST contain at least three original sample repositories under `bench/repos/`, each with a handful of files in at least three languages overall, no secret-shaped literals and no third-party code.
- **FR-002**: Each sample MUST have a committed case file with reference documents (id, title, cited body) and at least six questions, each with expected evidence files and answer terms.
- **FR-003**: The benchmark MUST copy each sample into a temporary git repository with a fixed author, date and message, scan it with no scanner checks, write the reference documents with `write_doc`, and build the index.
- **FR-004**: The benchmark MUST run each question against `bm25` (keyword-only) and `hybrid` search and report Recall@1, Recall@3, Recall@5, MRR, citation match rate and the SC-004-style score, per sample and overall (macro over questions).
- **FR-005**: Recall@k MUST be the share of a question's evidence files cited by its top-k hits, averaged over questions; MRR MUST be the mean of 1/rank of the first hit citing an evidence file (0 when none in the top 10).
- **FR-006**: The SC-004-style score MUST count a question when an evidence file is cited in the top 5 and every answer term occurs in the top-5 text.
- **FR-007**: The Existence Ratio MUST be computed from the pack's written documents (excluding the generated tree and security documents) against its code map, and returned with the missing entity names.
- **FR-008**: When vector search is unavailable, `hybrid` MUST be reported as `{"skipped": "<reason>"}`.
- **FR-009**: The benchmark MUST make no model or network call and write nothing outside its temporary folder, except a report file when asked.
- **FR-010**: Reports MUST contain no absolute local path.
- **FR-011**: `docs/evaluation.md` MUST describe the benchmark, its metrics and how to run it.

### Key Entities

- **Sample repository**: plain files under `bench/repos/<name>/`.
- **Case file**: `bench/cases/<name>.json` with `docs` and `questions`.
- **Report**: JSON with `environment`, `repos.<name>.<mode>` metrics, `overall.<mode>` and `existence`.

## Non-Functional Requirements

- **NFR-001**: The full benchmark runs in under 2 minutes on a laptop CPU with the model.
- **NFR-002**: Functions ≤ 50 lines; standard library only (no new dependency).
- **NFR-003**: Tests run offline, keyword-only, with tiny fixtures and the embedding model mocked.

## Non-Goals

- Measuring documents written by a model (the reference documents are fixed; the Existence Ratio function works on any pack).
- A model judge, generated questions or a CLI command (the benchmark is a development module).
- Changing retrieval, the pack format or any dependency.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Two runs on the same code and assets produce identical metrics.
- **SC-002**: The decision record contains measured `bm25` and `hybrid` numbers from a run with the bundled model.
- **SC-003**: The benchmark covers ≥ 3 samples and ≥ 18 questions.
- **SC-004**: The full test suite and ruff pass, with tests for each metric's success and edge paths.

## Acceptance Criteria

- **AC-1** (FR-001, FR-002): `bench/` holds three samples and three case files; `tests/test_bench.py` validates that every citation and evidence file exists in its sample.
- **AC-2** (FR-003, FR-004, FR-005, FR-006): on a tiny fixture with a known ranking, Recall@k, MRR and score equal hand-computed values.
- **AC-3** (FR-007): a document with two real and one invented entity yields 2/3 and names the invented one; no entities yields null.
- **AC-4** (FR-008): without the model, hybrid is skipped with a reason; with a mocked model, hybrid is measured.
- **AC-5** (FR-009, FR-010): the report has no absolute path; the test suite runs offline.
- **AC-6** (FR-011): `docs/evaluation.md` documents the benchmark.

## Assumptions

- The bundled model `BAAI/bge-small-en-v1.5` and the tree-sitter parsers are what a release ships; the release benchmark runs with both.
- Reference documents are written to resemble what a careful agent writes: sections with citations and inline code names.
