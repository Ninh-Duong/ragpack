# Feature Specification: ragpack core: scan a repository into a RAG Pack

**Feature Branch**: `001-ragpack-core`

**Created**: 2026-12-17

**Status**: Clarified

**Input**: User description: "A repository that scans other repositories and renders a RAG for each one: what the repository does, how to use it, its security, and a direction for applying RAG docs back to the scanned repository. Example: a repository that converts images to text."

## Context

### Problem

Understanding an unfamiliar repository takes a long time. Its README is often missing or stale, usage and run steps are scattered, and its security posture is unknown. AI agents that work on the repository lack a reliable, structured knowledge source and re-read the code on every task.

### Prior art (researched 2026-12-17, extended 2026-12-18)

| Group | Examples | What they stop at |
|---|---|---|
| Repo → wiki generators | DeepWiki (Cognition, closed), Google Code Wiki, [deepwiki-open](https://sourceforge.net/mirror/deepwiki-open/), [OpenDeepWiki](https://github.com/topics/deepwiki), [RepoWiki](https://github.com/he-yufeng/RepoWiki), [RepoDocs](https://pypi.org/project/repodocs/), [CodeWiki (FSoft)](https://arxiv.org/pdf/2510.24428v5) | Human-readable wiki pages, with Q&A in some of them |
| Repo → LLM context packers | Repomix, gitingest, code2prompt, the `llms.txt` convention, Context7 | One big context dump or library docs, with no structure, evaluation or security |
| Code Q&A products | Sourcegraph Cody, Greptile, Cursor, Copilot | Closed indexes inside one product |
| Security scanners | Semgrep, CodeQL, gitleaks, trufflehog, OSV-scanner | Raw findings, not readable documentation |

Lessons taken from them:

- deepwiki-open and RepoWiki: Mermaid diagrams, source links, and regenerating only changed pages.
- CodeWiki: decomposing a repository by module gives better documentation than one pass over the whole tree.
- Repomix: tree-sitter compression and secret checks at ingest; whole-file exclusion causes false positives on sample credentials, so ragpack redacts lines instead.
- Context7: an MCP server that returns reranked chunks within a token budget is the retrieval pattern agents already use.

### Gap ragpack fills

1. **A standard RAG Pack as the product.** One documented format that any agent or RAG system can load, not only a wiki for people to read.
2. **Security and ops as first-class sections.** Scanner results become a readable "security posture" section, alongside how to install, configure and run.
3. **Self-evaluation.** ragpack generates question–answer pairs about the repository and measures how well the pack answers them.
4. **Write-back.** ragpack can propose the docs, `llms.txt` and an agent guide to the scanned repository as a patch the user reviews.

### Benchmarks and datasets to reuse

- [CodeWikiBench](https://arxiv.org/pdf/2510.24428v5): repository-level documentation quality, scored with hierarchical rubrics.
- [SWD-Bench](https://arxiv.org/abs/2604.06793) (April 2026): 4,170 entries mined from pull requests; scores documentation through QA.
- [SWE-QA](https://arxiv.org/pdf/2509.14635): 720 repository-level QA pairs over 15 Python repositories, comparing RAG and agents.
- [StackRepoQA](https://arxiv.org/pdf/2603.26567): 1,318 real developer questions; compares file-level RAG with graph RAG.
- [Code-QA-Bench](https://arxiv.org/abs/2605.29277): synthesizes a QA benchmark for any repository, the model for ragpack's self-evaluation.

### Pipeline sketch

```text
        target repository (local folder) + scan profile
                          │
                ingest: tracked files only, skip ignored and secret files
                          │
                redact: secret lines → [REDACTED:type]
                          │
     ┌────────────────────┼─────────────────────┐
     ▼                    ▼                     ▼
code map (tree-sitter) security scan         ops discovery
symbols, entry points, gitleaks, OSV-scanner, README, build files,
modules, folder tree   Semgrep               CI, config examples
     └────────────────────┼─────────────────────┘
                          ▼
     synthesis by a model: the connected agent through MCP tools (default)
                    or ragpack's own configured model
                          ▼
                citation check: unsupported statements → inferred
                          ▼
                RAG Pack (versioned format)
   manifest + docs (Markdown + frontmatter) + chunks + embeddings
   + findings + llms.txt + llms-full.txt
                          │
     ┌────────────────────┼─────────────────────┐
     ▼                    ▼                     ▼
 MCP query / CLI     self-evaluation       write-back patch
 (hybrid search)     (generated QA)        (ragpack/.ai-context/)
```

## Clarifications

### Session 2026-12-18

- Q: Which repository sources does v1 scan? → A: A local repository folder chosen by the user only; URL scanning is out of scope.
- Q: How does ragpack understand code? → A: A tree-sitter map (symbols, entry points, modules), then a model writes docs per module cluster.
- Q: Which documents does a pack contain? → A: Five fixed documents (overview, architecture, usage, ops, security), one page per main module, an annotated folder tree, and Mermaid diagrams; output in English.
- Q: Who is the primary reader of a pack? → A: An AI agent; humans are secondary. Markdown with YAML frontmatter, JSONL chunks, JSON findings, `llms.txt` and `llms-full.txt`.
- Q: Which model writes the docs? → A: By default the agent connected through MCP, using deterministic ragpack tools; optionally ragpack's own configured model (Claude API or a local Ollama model).
- Q: Which security checks run, and what if a file holds a secret? → A: gitleaks, OSV-scanner and Semgrep, bundled with ragpack; secret lines are redacted to `[REDACTED:type]` before content reaches the pack, an agent or a model.
- Q: How do agents retrieve from a pack? → A: An MCP server and a CLI `ragpack query` command, with hybrid keyword (BM25) and vector search; embeddings come from a bundled local ONNX model on CPU.
- Q: How is pack quality evaluated? → A: A model generates questions, answers and evidence files from the source code; an answer counts as supported when the retrieved chunks cite the evidence files and a model judge confirms the content.
- Q: What form does write-back take? → A: A `.patch` file only; every written file goes under `ragpack/.ai-context/` in the target repository, nothing at its root.
- Q: How are scan size and time controlled? → A: The user picks a scan profile (for example quick, standard, deep) before each scan; each profile publishes its depth, size limits and time budget.
- Q: Are the desktop app and installer part of this feature? → A: No; they are feature 002, which depends on this core.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Scan a repository into a RAG Pack (Priority: P1)

A developer points ragpack at a local repository folder (for example an image-to-text converter), picks a scan profile, and receives a RAG Pack. The pack explains what the repository does, its folder structure, its main components and entry points, and how to install, configure and run it. Every section cites the files it came from. The developer's AI agent can drive the scan through ragpack's MCP tools, or ragpack can generate the pack with its own configured model.

**Why this priority**: The pack is the core product; every other story consumes it.

**Independent Test**: Scan a small sample repository and check that the pack contains the five fixed documents, module pages, an annotated folder tree, a manifest and `llms.txt`, each document with file citations and valid frontmatter.

**Acceptance Scenarios**:

1. **Given** a local repository with a README and source code, **When** the user runs a scan on its folder with a chosen profile, **Then** a pack is written with overview, architecture, usage, ops and security documents, module pages, an annotated folder tree and a manifest naming the repository revision and the profile.
2. **Given** a repository without a README, **When** it is scanned, **Then** the pack still describes its purpose from the code and labels those statements as inferred.
3. **Given** a repository containing `.env` files or secrets, **When** it is scanned, **Then** no secret value appears anywhere in the pack or in any MCP tool result.
4. **Given** an agent connected to the ragpack MCP server, **When** it calls the map, tree, read and write-doc tools, **Then** the pack it writes passes the same citation check as a pack made by ragpack's own model.
5. **Given** no agent and no configured model, **When** the user runs a scan, **Then** ragpack writes the deterministic parts (folder tree, code map, findings, index) and states which documents still need a model.

---

### User Story 2 - Security posture section (Priority: P2)

The developer, or their agent, reads the security section of the pack. It summarizes leaked-secret locations (never values), vulnerable dependencies and static-analysis findings, with severity, the files affected and a suggested fix.

**Why this priority**: Security is a stated goal of the idea and the clearest gap in existing wiki generators.

**Independent Test**: Scan a sample repository seeded with a fake secret and a known-vulnerable dependency, and check that both appear in `findings.json` and `security.md` with location and severity, without the secret value.

**Acceptance Scenarios**:

1. **Given** a repository with a vulnerable dependency, **When** it is scanned, **Then** the security section lists the package, version, advisory ID and severity.
2. **Given** a scanner fails or is unavailable, **When** a scan runs, **Then** the pack states which checks were skipped instead of claiming the repository is clean.
3. **Given** a source file with a secret on one line, **When** it is scanned, **Then** that line is replaced with `[REDACTED:<type>]` and the rest of the file stays available to the pack.

---

### User Story 3 - Agents retrieve from the pack (Priority: P2)

An AI agent working on the scanned repository queries the pack through MCP or the CLI and gets the relevant chunks with citations, instead of re-reading the whole codebase.

**Why this priority**: Retrieval by agents is what makes this a RAG Pack rather than a wiki.

**Independent Test**: Load a pack, ask a set of questions about the repository through the MCP query tool and `ragpack query`, and check that the returned chunks cite the correct files.

**Acceptance Scenarios**:

1. **Given** a pack, **When** an agent asks "how do I run this project?", **Then** the top results include the ops chunk citing the run instructions' source files.
2. **Given** a question naming a function or file exactly, **When** it is queried, **Then** the chunk containing that symbol ranks among the top results.

---

### User Story 4 - Self-evaluation score (Priority: P3)

After a scan, ragpack generates question–answer pairs from the repository's source code, answers them from the pack, and reports a quality score with the questions it failed.

**Why this priority**: It makes pack quality measurable and comparable across versions, but it is not needed for a first useful pack.

**Independent Test**: Run evaluation on a scanned sample repository and check that the report contains a score, the number of questions and each failed question.

**Acceptance Scenarios**:

1. **Given** a pack, **When** evaluation runs, **Then** a report shows a score, the questions asked, each question's evidence files and which answers were not supported by the pack.

---

### User Story 5 - Write-back to the scanned repository (Priority: P3)

The developer asks ragpack to propose the generated docs, `llms.txt` and an agent guide for the scanned repository. ragpack writes a `.patch` file that the developer reviews and applies themselves.

**Why this priority**: It closes the loop described in the idea ("apply RAG docs to the scanned repository"), but it depends on the pack being good first.

**Independent Test**: Run write-back on a sample repository and check that the result is a `.patch` file whose paths are all under `ragpack/.ai-context/`, and that the target repository's files and git state are unchanged.

**Acceptance Scenarios**:

1. **Given** a pack and a target repository, **When** the user asks for write-back, **Then** ragpack writes a `.patch` file and changes nothing in the target repository.
2. **Given** the patch, **When** it is inspected, **Then** every path in it is under `ragpack/.ai-context/` (`llms.txt`, `AGENTS.md`, `CLAUDE.md`, the pack, human-readable docs).

### Edge Cases

- A very large repository, a monorepo, or one with generated and vendored code: the scan profile's size limits apply and skipped paths are listed in the manifest.
- Binary-heavy repositories (images, models) and notebooks.
- Repositories in languages tree-sitter does not support: those files are summarized from text and their statements labeled inferred.
- A model provider that is unavailable or rate-limited mid-scan: deterministic outputs are kept and unfinished documents are reported.
- An agent that disconnects mid-scan: the pack records which documents were written.
- A scan that exceeds its profile's time budget: it stops at the budget and reports what was not covered.
- A rescan after code changes: only the affected sections should change.
- A secret-like string that is only sample data: it is still redacted, never shown.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST scan a repository given as a local git repository folder chosen by the user, and MUST refuse a folder that is not a git repository with a clear reason.
- **FR-002**: Scanning a repository by URL is out of scope; the user clones it first.
- **FR-003**: System MUST produce a RAG Pack in one documented, versioned format that contains `manifest.json`, Markdown documents with YAML frontmatter (`id`, `section`, `citations`, `inferred`), `chunks.jsonl`, embeddings, `findings.json`, `llms.txt` and `llms-full.txt`.
- **FR-004**: Every generated statement MUST cite its source files; statements without direct evidence MUST be labeled as inferred. System MUST check citations automatically against the repository revision.
- **FR-005**: System MUST exclude git-ignored files and known secret files from the pack, redact any line holding a secret to `[REDACTED:<type>]` before the content reaches the pack, an agent or a model, and report found secrets by location and type only.
- **FR-006**: System MUST produce a security section (`security.md` and `findings.json`) from gitleaks, OSV-scanner and Semgrep, and MUST state which checks were skipped or failed.
- **FR-007**: System MUST provide retrieval over a pack through an MCP server and a CLI `ragpack query` command, using hybrid keyword (BM25) and vector search, returning chunks with citations.
- **FR-008**: System MUST expose deterministic MCP tools for an agent to build a pack (at least: code map, folder tree, scan, read redacted file, write document, verify citations, build index, query, evaluate). System MAY generate documents with its own model when the user configures one (Claude API or a local Ollama model); the provider used MUST be named in the manifest.
- **FR-009**: System MUST compute chunk embeddings with a local ONNX embedding model on CPU and store vectors as files next to the pack.
- **FR-010**: System SHOULD regenerate only the sections affected by code changes on a rescan.
- **FR-011**: System SHOULD generate QA pairs with evidence files from the source code and report a pack quality score based on citation match and a model judge.
- **FR-012**: System SHOULD write write-back output as a `.patch` file only, with every path under `ragpack/.ai-context/`, and MUST NOT modify the target repository's files or git state. *(Amended by feature 005: an opt-in root pointer adds one line to the repository-root `AGENTS.md` or `CLAUDE.md` in the patch.)*
- **FR-013**: Pack content MUST be written in English; the manifest records the content language. *(Amended by feature 005: `language` in `ragpack.toml` changes the language model-written documents are asked for; the default stays English.)*
- **FR-014**: System MUST include an annotated folder tree of the scanned repository: each folder's role, main languages, file count and lines of code, and marked entry points, tests and configuration files.
- **FR-015**: System MUST let the user choose a scan profile before each scan (at least quick, standard and deep). Each profile defines analysis depth, size limits and a published time budget, and the manifest records the profile used.
- **FR-016**: Documents MUST include Mermaid diagrams for architecture and main flows where the code map supports them.
- **FR-017**: System MUST generate one document page per main module, in addition to the five fixed documents.

### Key Entities

- **Target repository**: the local folder being scanned; identified by path and git revision.
- **Scan profile**: a named setting (quick, standard, deep) with depth, size limits and time budget.
- **RAG Pack**: the versioned output folder: manifest, documents, chunks, embeddings, findings, `llms.txt`, `llms-full.txt`.
- **Document**: a Markdown page with YAML frontmatter (overview, architecture, usage, ops, security, module pages, folder tree) and citations.
- **Chunk**: a retrievable unit with text, source citations and metadata (section, language, symbols).
- **Finding**: a security issue with type, severity, location and suggested fix, never the secret value.
- **MCP tool**: a deterministic operation ragpack exposes to a connected agent.
- **Evaluation report**: generated questions, evidence files, answers, support status and a score.
- **Write-back patch**: a `.patch` file adding files under `ragpack/.ai-context/` in the target repository.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A developer or agent can understand what a scanned sample repository does and how to run it from the pack alone, in under 10 minutes.
- **SC-002**: Each scan profile publishes its time budget and size limits, and on sample repositories within those limits the deterministic part of a scan (map, tree, security scan, index) finishes within the budget.
- **SC-003**: Zero secret values appear in packs or MCP tool results generated from sample repositories seeded with fake secrets.
- **SC-004**: On a fixed set of sample repositories, the pack answers at least 80% of generated questions with supported answers. This threshold is a baseline, confirmed after the first measurement.
- **SC-005**: Every document section in a pack carries at least one source citation that passes the automatic citation check.

## Assumptions

- ragpack is a standalone tool and does not depend on batonworks. Integration with batonworks (reading packs through its knowledge-base tools) is out of scope for this feature.
- The first users are individual developers running ragpack locally on their own or open-source repositories, often through an AI agent (for example Claude, Codex or Antigravity).
- gitleaks, OSV-scanner, Semgrep and the ONNX embedding model are bundled by the installer (feature 002); this feature consumes them and does not download anything at run time.
- The desktop app and installer (Tauri with a Python sidecar, Windows first, one-click MCP registration for Antigravity, Claude and Codex, multi-repo management) are feature 002, which depends on this feature.
- Implementation language, libraries and the exact profile budgets are decided in `/speckit-plan`, not here.
