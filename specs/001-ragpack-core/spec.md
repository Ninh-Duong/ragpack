# Feature Specification: ragpack core: scan a repository into a RAG Pack

**Feature Branch**: `001-ragpack-core`

**Created**: 2026-12-17

**Status**: Draft

**Input**: User description: "A repository that scans other repositories and renders a RAG for each one: what the repository does, how to use it, its security, and a direction for applying RAG docs back to the scanned repository. Example: a repository that converts images to text."

## Context

### Problem

Understanding an unfamiliar repository takes a long time. Its README is often missing or stale, usage and run steps are scattered, and its security posture is unknown. AI agents that work on the repository lack a reliable, structured knowledge source and re-read the code on every task.

### Prior art (researched 2026-12-17)

| Group | Examples | What they stop at |
|---|---|---|
| Repo → wiki generators | DeepWiki (Cognition, closed), Google Code Wiki, [deepwiki-open](https://sourceforge.net/mirror/deepwiki-open/), [OpenDeepWiki](https://github.com/topics/deepwiki), [RepoWiki](https://github.com/he-yufeng/RepoWiki), [RepoDocs](https://pypi.org/project/repodocs/), [CodeWiki (FSoft)](https://arxiv.org/pdf/2510.24428v5) | Human-readable wiki pages, with Q&A in some of them |
| Repo → LLM context packers | Repomix, gitingest, code2prompt, the `llms.txt` convention, Context7 | One big context dump or library docs, with no structure, evaluation or security |
| Code Q&A products | Sourcegraph Cody, Greptile, Cursor, Copilot | Closed indexes inside one product |
| Security scanners | Semgrep, CodeQL, gitleaks, trufflehog, OSV-scanner | Raw findings, not readable documentation |

### Gap ragpack fills

1. **A standard RAG Pack as the product.** One documented format that any agent or RAG system can load, not only a wiki for people to read.
2. **Security and ops as first-class sections.** Scanner results become a readable "security posture" section, alongside how to install, configure and run.
3. **Self-evaluation.** ragpack generates question–answer pairs about the repository and measures how well the pack answers them.
4. **Write-back.** ragpack can propose the docs, `llms.txt` and an agent guide to the scanned repository as a change the user reviews, and refresh them when the code changes.

### Benchmarks and datasets to reuse

- [CodeWikiBench](https://arxiv.org/pdf/2510.24428v5): repository-level documentation quality, scored with hierarchical rubrics.
- [SWD-Bench](https://arxiv.org/abs/2604.06793) (April 2026): 4,170 entries mined from pull requests; scores documentation through QA.
- [SWE-QA](https://arxiv.org/pdf/2509.14635): 720 repository-level QA pairs over 15 Python repositories, comparing RAG and agents.
- [StackRepoQA](https://arxiv.org/pdf/2603.26567): 1,318 real developer questions; compares file-level RAG with graph RAG.
- [Code-QA-Bench](https://arxiv.org/abs/2605.29277): synthesizes a QA benchmark for any repository, the model for ragpack's self-evaluation.

### Pipeline sketch

```text
            target repository (local path or URL)
                          │
     ┌────────────────────┼─────────────────────┐
     ▼                    ▼                     ▼
understand code      security scan          ops discovery
(structure, symbols,  (secrets, dependency   (install, config,
 entry points)         vulns, static rules)   run, test)
     └────────────────────┼─────────────────────┘
                          ▼
                RAG Pack (versioned format)
   docs (markdown) + chunks + metadata + embeddings + llms.txt
                          │
     ┌────────────────────┼─────────────────────┐
     ▼                    ▼                     ▼
 readable wiki     retrieval for agents     write-back proposal
                   (e.g. an MCP server)     (change to target repo)
                          │
                          ▼
              self-evaluation (generated QA score)
```

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Scan a repository into a RAG Pack (Priority: P1)

A developer points ragpack at a local repository (for example an image-to-text converter) and receives a RAG Pack folder. The pack explains what the repository does, its main components and entry points, and how to install, configure and run it. Every section cites the files it came from.

**Why this priority**: The pack is the core product; every other story consumes it.

**Independent Test**: Scan a small sample repository and check that the pack contains overview, architecture, usage and ops docs, each with file citations and a manifest.

**Acceptance Scenarios**:

1. **Given** a local repository with a README and source code, **When** the user runs a scan on its path, **Then** a pack is written with overview, architecture, usage and ops documents and a manifest naming the repository revision.
2. **Given** a repository without a README, **When** it is scanned, **Then** the pack still describes its purpose from the code and labels those statements as inferred.
3. **Given** a repository containing `.env` files or secrets, **When** it is scanned, **Then** no secret value appears anywhere in the pack.

---

### User Story 2 - Security posture section (Priority: P2)

The developer reads a security section in the pack. It summarizes leaked-secret locations (never values), vulnerable dependencies and static-analysis findings in plain language, with severity and the files affected.

**Why this priority**: Security is a stated goal of the idea and the clearest gap in existing wiki generators.

**Independent Test**: Scan a sample repository seeded with a fake secret and a known-vulnerable dependency, and check that both appear in the security section with location and severity, without the secret value.

**Acceptance Scenarios**:

1. **Given** a repository with a vulnerable dependency, **When** it is scanned, **Then** the security section lists the package, version, advisory ID and severity.
2. **Given** a security scanner is not installed, **When** a scan runs, **Then** the pack states which checks were skipped instead of claiming the repository is clean.

---

### User Story 3 - Agents retrieve from the pack (Priority: P2)

An AI agent working on the scanned repository queries the pack and gets the relevant chunks with citations, instead of re-reading the whole codebase.

**Why this priority**: Retrieval by agents is what makes this a RAG Pack rather than a wiki.

**Independent Test**: Load a pack, ask a set of questions about the repository, and check that the returned chunks cite the correct files.

**Acceptance Scenarios**:

1. **Given** a pack, **When** an agent asks "how do I run this project?", **Then** the top results include the ops chunk citing the run instructions' source files.

---

### User Story 4 - Self-evaluation score (Priority: P3)

After a scan, ragpack generates question–answer pairs about the repository, answers them from the pack, and reports a quality score with the questions it failed.

**Why this priority**: It makes pack quality measurable and comparable across versions, but it is not needed for a first useful pack.

**Independent Test**: Run evaluation on a scanned sample repository and check that the report contains a score, the number of questions and each failed question.

**Acceptance Scenarios**:

1. **Given** a pack, **When** evaluation runs, **Then** a report shows a score, the questions asked and which answers were not supported by the pack.

---

### User Story 5 - Write-back to the scanned repository (Priority: P3)

The developer asks ragpack to propose the generated docs, `llms.txt` and an agent guide as a change to the scanned repository. They review the change before anything is applied.

**Why this priority**: It closes the loop described in the idea ("apply RAG docs to the scanned repository"), but it depends on the pack being good first.

**Independent Test**: Run write-back on a sample repository and check that the result is a reviewable change (a branch or patch) that the user must approve, and that existing files are not overwritten silently.

**Acceptance Scenarios**:

1. **Given** a pack and a target repository, **When** the user asks for write-back, **Then** ragpack prepares a branch or patch and applies nothing to the default branch without approval.

### Edge Cases

- A very large repository, a monorepo, or one with generated and vendored code.
- Binary-heavy repositories (images, models) and notebooks.
- Repositories in languages the code analyzer does not support.
- A model provider that is unavailable or rate-limited mid-scan.
- A rescan after code changes: only the affected sections should change.
- A private repository URL that needs credentials.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST scan a repository given as a local path.
- **FR-002**: System MUST scan a repository given as a URL [NEEDS CLARIFICATION: which hosts first: GitHub only, or GitLab and Bitbucket too? Public only, or private with the user's credentials?].
- **FR-003**: System MUST produce a RAG Pack in one documented, versioned format that contains markdown docs (overview, architecture, usage, ops, security), retrieval chunks with metadata, a manifest with the repository revision, and an `llms.txt`.
- **FR-004**: Every generated statement MUST cite its source files; statements without direct evidence MUST be labeled as inferred.
- **FR-005**: System MUST exclude secrets and git-ignored files from the pack and report found secrets by location and type only.
- **FR-006**: System MUST produce a security section from secret, dependency and static-analysis checks, and MUST state which checks were skipped.
- **FR-007**: System MUST provide retrieval over a pack for agents [NEEDS CLARIFICATION: delivery: an MCP server, a library API, a CLI query command, or several?].
- **FR-008**: System MUST support a configurable language-model provider [NEEDS CLARIFICATION: which providers first: Claude, OpenAI, local models such as Ollama? Is a fully offline mode required for v1?].
- **FR-009**: System MUST compute embeddings for chunks [NEEDS CLARIFICATION: local embedding model or provider API; which vector store format?].
- **FR-010**: System SHOULD regenerate only the sections affected by code changes on a rescan.
- **FR-011**: System SHOULD generate QA pairs and report a pack quality score.
- **FR-012**: System SHOULD propose write-back as a reviewable branch or patch, never a direct change to the default branch.
- **FR-013**: Output language [NEEDS CLARIFICATION: English only, or also Vietnamese and other languages?].

### Key Entities

- **Target repository**: the repository being scanned; identified by path or URL and a revision.
- **RAG Pack**: the versioned output folder: manifest, documents, chunks, embeddings, `llms.txt`, security report.
- **Document**: a markdown page in the pack (overview, architecture, usage, ops, security) with citations.
- **Chunk**: a retrievable unit with text, source citations and metadata (section, language, symbols).
- **Finding**: a security or quality issue with type, severity and location, never the secret value.
- **Evaluation report**: generated questions, answers, support status and a score.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A developer can understand what a scanned sample repository does and how to run it from the pack alone, in under 10 minutes.
- **SC-002**: A scan of a repository of about 10,000 lines of code completes in under 10 minutes [NEEDS CLARIFICATION: target size and time budget].
- **SC-003**: Zero secret values appear in packs generated from sample repositories seeded with fake secrets.
- **SC-004**: On a fixed set of sample repositories, the pack answers at least 80% of generated questions with supported answers [NEEDS CLARIFICATION: confirm threshold and sample set].
- **SC-005**: Every document section in a pack carries at least one source citation.

## Assumptions

- ragpack is a standalone tool and does not depend on batonworks. Integration with batonworks (reading packs through its knowledge-base tools) is out of scope for this feature.
- The first users are individual developers running ragpack locally on their own or open-source repositories.
- Existing open-source scanners (for example gitleaks, OSV-scanner, Semgrep) are used rather than reimplemented, and are optional at runtime.
- Implementation language and packaging are decided in `/speckit-plan`, not here.
