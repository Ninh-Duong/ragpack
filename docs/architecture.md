# Architecture

ragpack turns a local git repository into a RAG Pack. Deterministic work runs inside ragpack; prose documents are written by a model: by default the AI agent connected through MCP, optionally ragpack's own configured model.

```mermaid
flowchart TD
  R[Local git repository] --> L[ingest: git ls-files, skip ignored, secret and binary files, profile limits]
  L --> FP[file pass: read each file once; sha256, binary check, built-in redaction hits, code-map entry; reuse unchanged entries]
  L --> S[security, on a background thread: gitleaks without ignored folders, OSV-scanner, Semgrep]
  FP --> X[redact: merge scanner lines + built-in hits]
  S --> X
  X --> C[codemap: modules from file entries; imports resolved to files, module depends_on]
  C --> F[fixed docs: tree.md, security.md]
  F --> I[index: chunks, BM25, embeddings, llms.txt]
  I --> P[(RAG Pack)]
  P --> A{who writes the prose docs?}
  A -->|default| M[agent via MCP: read_file, write_doc]
  A -->|optional| O[ragpack scan or generate: Claude Code, Claude API or Ollama]
  M --> V[citation check, inferred labels, Mermaid and support checks, range anchors]
  O --> V
  V --> P
  P --> Q[query: MCP or CLI]
  P --> E[self-evaluation]
  P --> W[write-back .patch]
  G[git diff + untracked] --> IM[impact: modules, documents, importers]
  P --> IM
```

## Scan speed and the time budget

- One deadline (start + profile budget) covers every stage. Scanners run on a background thread during the file pass; each gets only the time left and is stopped at the deadline.
- After the deadline, files are still hashed and redacted (packs never carry secrets), but symbols are no longer parsed, the index stage is skipped and embedding stops between batches, keeping the finished vectors. Each cut is listed in `manifest.skipped_checks`.
- Rescans reuse the code-map entries of files whose sha256 did not change and the vectors of unchanged chunk text, and the osv-scanner result while no package file changed, so their cost follows what changed (see [pack-format.md](pack-format.md#incremental-rescans)).

## Code graph

- Each parsed file's import statements come from the same tree-sitter parse as its symbols (`codemap.parse_source`). `graph.resolve` maps them to repository files when the code map is assembled; modules get `depends_on`.
- `graph.pagerank` ranks files over the import graph (standard-library power iteration, ties in path order). The own model picks context files by this rank after the README and entry points; `tree.md` shows the module dependency graph and the most imported files.
- `impact` (CLI and MCP) runs `git diff --name-only` against a base revision in the pack's repository and reports the changed files, their modules, the documents to review and the files that import them.

## Modules

| Module | Role |
|---|---|
| `ingest.py` | file listing, exclusions, revision, hashes |
| `redact.py` | line-level secret redaction |
| `security.py` | runs scanners, normalizes findings, renders `security.md` |
| `codemap.py` | languages, roles, symbols and imports (one parse), modules, annotated folder tree |
| `graph.py` | import names, resolution to files, PageRank, module dependency diagram |
| `sql.py` | objects and references of SQL files |
| `search.py` | code chunks, search over several queries, who uses what |
| `impact.py` | git changes → modules, documents, importers |
| `pack.py` | pack format, citation check, `write_doc`, scan pipeline, `read_file` |
| `freshness.py` | range anchors, re-anchoring on rescan, `ragpack check` report ([freshness.md](freshness.md)) |
| `validate.py` | Mermaid checks and claim-support warnings for `write_doc` |
| `index.py` | chunks, embeddings, hybrid search, `llms.txt` |
| `concepts.py` | checks the concepts a model named, draws their diagram, finds related documents ([concepts.md](concepts.md)) |
| `evaluate.py` | `eval_check`, `eval_record` |
| `bench.py` | offline benchmark over `bench/` samples: Recall@k, MRR, SC-004-style score, Existence Ratio (development only) |
| `storage.py` | where packs are, their size, copies and deletion |
| `writeback.py` | patch builder |
| `agentfiles.py` | AGENTS.md, SKILL.md, module rules and the optional root pointer for write-back |
| `exports.py` | `findings.sarif` (SARIF 2.1.0) and `sbom.cdx.json` (CycloneDX, from the packages of the one osv-scanner run) |
| `steering.py` | reads `ragpack.toml`; steering for briefs, extra pages, output language |
| `tokens.py` | token counts (bundled tokenizer or estimate) and `max_tokens` budgets |
| `llm.py` | write runs: context, retries, events, own model (Claude SDK, Ollama HTTP) |
| `progress.py` | turns finished work into a percentage and progress events |
| `programs.py` | finds other programs and runs Git, safe for repositories you do not trust ([security.md](security.md)) |
| `writers.py` | who can write; runs Claude Code without tools in a process tree that ends with ragpack |
| `usage.py` | models and remaining usage of an agent, without a model request |
| `health.py` | check of the agents at the app start, with a cleaned log |
| `agents.py` | the sources of models for the chat: Claude Code, Antigravity, Codex, Claude API, Ollama |
| `chat_tools.py` | the read-only tools of the chat and the ledger of what they returned |
| `chat.py` | one question: prompt, check, correction; history and evaluation |
| `people.py`, `reviews.py` | who knows what from Git; handover and review skill; comments of GitHub and Bitbucket |
| `cli.py`, `cli_chat.py`, `mcp_server.py` | the entry points |

## Principles in code

- Nothing reaches a model or an agent without passing through `redact_text`.
- Nothing is downloaded at run time: scanners, parsers and the embedding model come from `assets/` (see [development.md](development.md)).
- The manifest never stores the absolute repository path; `repo_path.json` (local only, never written back) maps a pack to its repository.
