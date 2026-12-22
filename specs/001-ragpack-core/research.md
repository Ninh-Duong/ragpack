# Research: ragpack core

Date: 2026-12-18. Each decision follows the constitution's Simplicity principle: standard library first, one dependency only where it replaces real work.

## R1. Who writes the documents

- **Decision**: Agent-driven by default. The MCP server exposes deterministic tools; the connected agent reads the code map and redacted files, then calls `write_doc`. ragpack's own model (`generate` command) is optional and uses the same tools in-process.
- **Rationale**: Needs no API key; works with every MCP client. MCP sampling (server asking the client's model) is deprecated as of protocol version 2026-07-28 (SEP-2577) and is not documented by Claude Code, Codex or Antigravity.
- **Alternatives**: MCP sampling (deprecated, poor client support); own model only (needs a key, against the default-local principle).
- **Sources**: [MCP sampling spec](https://modelcontextprotocol.io/specification/2026-07-28/client/sampling), [Claude Code issue #1785](https://github.com/anthropics/claude-code/issues/1785).

## R2. Language and packaging

- **Decision**: Python ≥ 3.11, managed with `uv`, a single package `ragpack` under `src/`. Entry points: `ragpack` (CLI) and `ragpack mcp` (stdio MCP server).
- **Rationale**: Best ecosystem for tree-sitter, ONNX embeddings and scanner glue; packages into one sidecar executable for feature 002 with PyInstaller.
- **Alternatives**: TypeScript (weaker embedding story), Go (no first-class MCP and tree-sitter tooling in one place).

## R3. Code understanding

- **Decision**: `tree-sitter-language-pack` 2.x for parsing: `pack_with_config(PackConfig(cache_dir=<assets>/parsers))`, then `pack.process(source, ProcessConfig(language=...))`, reading `result.structure` (kind, name, span, children). Parsers are downloaded at build time (`pack.download([...])` in `scripts/fetch_assets.py`); at run time a language is processed only if it is in `pack.downloaded_languages()`, so nothing is fetched. Without the assets folder (development), the library's default cache is used under the same rule. A file in an unsupported language gets a text-only entry (line count, first comment) and its statements are inferred.
- **Rationale**: One dependency covers 300+ grammars with a uniform API (`get_parser(name)`).
- **Alternatives**: individual grammar wheels (many dependencies), regex symbol scraping (wrong on nested code).
- **Risk**: 1.x downloads parsers on demand; the build step must pin the version and verify offline loading (task in tasks.md).
- **Source**: [tree-sitter-language-pack on PyPI](https://pypi.org/project/tree-sitter-language-pack).

## R4. Embeddings and vector storage

- **Decision**: `fastembed` with `BAAI/bge-small-en-v1.5` (quantized ONNX, about 67 MB), loaded with `cache_dir=<assets>/models` and `local_files_only=True`. Vectors are saved as `vectors.npy` (numpy comes with fastembed); row *i* matches line *i* of `chunks.jsonl`.
- **Rationale**: fastembed wraps onnxruntime, the tokenizer and pooling in one call; no vector database is needed for packs of thousands of chunks (brute-force cosine in numpy is milliseconds).
- **Alternatives**: raw onnxruntime + tokenizers (more code to own), LanceDB/Parquet (extra dependency, no need at this scale).
- **Fallback**: if the model is missing, search uses BM25 only and the manifest lists `vector-search` as skipped.
- **Source**: [fastembed README](https://raw.githubusercontent.com/qdrant/fastembed/v0.10.0/README.md).

## R5. Keyword search

- **Decision**: BM25 in about 20 lines of standard-library Python inside `index.py`; hybrid score = reciprocal rank fusion of BM25 and vector ranks.
- **Rationale**: `rank-bm25` adds a dependency for a formula that fits on one screen.

## R6. Security scanners

- **Decision**: Run bundled binaries by subprocess with JSON output:
  - gitleaks: `gitleaks dir <repo> --report-format json --report-path - --redact`
  - OSV-scanner: `osv-scanner scan source -r <repo> --format json --offline-vulnerabilities` with a bundled local database
  - Semgrep: `semgrep scan --config <assets>/semgrep-rules --json --metrics off <repo>` with a bundled rule set (no registry download)
- **Rationale**: Constitution II forbids run-time downloads; each tool supports offline JSON output.
- **Fallback**: a missing or failing tool is recorded in `manifest.skipped_checks` with the reason, never as clean.
- **Risk**: Semgrep's Windows support is newer than its Linux support; verify in the installer feature (002).

## R7. Secret redaction

- **Decision**: Two layers. (1) Exclude known secret files (`.env*`, `*.pem`, `*.key`, `*.pfx`, `id_rsa*`, keystores). (2) Redact lines reported by gitleaks, plus a small built-in pattern list (private key headers, AWS/GitHub/Slack/Anthropic/OpenAI token prefixes, `password|secret|token|api_key = "<value>"`) so redaction still works when gitleaks is unavailable. A redacted line becomes `[REDACTED:<type>]`.
- **Rationale**: Security is never simplified away; the built-in list is the minimum guarantee for SC-003.

## R8. File listing

- **Decision**: `git ls-files -co --exclude-standard -z`, then remove secret files and apply the profile's size limits. The folder must be a git repository; the revision is `git rev-parse HEAD` plus a `dirty` flag.
- **Rationale**: Git already implements `.gitignore` rules exactly.

## R9. Frontmatter format

- **Decision**: Frontmatter is written as a single JSON object between `---` lines. JSON is valid YAML 1.2, so YAML readers parse it, and ragpack reads it with `json.loads`.
- **Rationale**: No YAML dependency.

## R10. Own model (optional)

- **Decision**: One function `complete(prompt) -> str`. Claude through the official `anthropic` SDK, installed as the optional extra `ragpack[claude]` and imported only when used; default model `claude-opus-5-5` with `output_config.effort = "high"` and server-side refusal fallback (`fallbacks: "default"`, beta `server-side-fallback-2026-07-01`); credentials resolved by the SDK (`ANTHROPIC_API_KEY`, `ant auth login` profile) or the OS credential store set by feature 002. Ollama through `urllib` `POST /api/chat` on localhost (no official SDK needed).
- **Rationale**: Official SDK for Claude (typed errors, retries); the extra keeps the default install free of it.

## R11. Scan profiles (concrete budgets)

Budgets cover the deterministic part (list, redact, scan, map, index) on a typical laptop.

| Profile | Max files | Max total size | Checks | Module pages | Budget |
|---|---|---|---|---|---|
| quick | 2,000 | 20 MB | gitleaks | top 5 modules | 1 min |
| standard | 20,000 | 200 MB | gitleaks, OSV-scanner, Semgrep (default rules) | top 15 modules | 5 min |
| deep | 100,000 | 1 GB | all, Semgrep extended rules | every module | 20 min |

Files beyond the limits are listed in `manifest.skipped_paths`; a scan that reaches its budget stops and records what was not covered.

## R12. Where packs live

- **Decision**: `<data dir>/packs/<repo-name>-<8-char hash of path>/`, where the data directory is `%LOCALAPPDATA%\ragpack-data` on Windows and `~/.local/share/ragpack` elsewhere; `--out` overrides it. Packs never go inside the scanned repository except through write-back.

## R13. Write-back patch

- **Decision**: Build the unified diff with `difflib` (new files diff against an empty file) for the text files of the pack under `ragpack/.ai-context/`, including `AGENTS.md` and `CLAUDE.md` pointer guides. `vectors.npy` is not included (binary; rebuilt by `ragpack index`). The patch applies with `git apply`.

## R14. Incremental rescan (FR-010)

- **Decision**: The manifest stores a SHA-256 per scanned file. A rescan recomputes the deterministic outputs and marks as `stale` every document that cites a changed file; only stale documents are rewritten.
