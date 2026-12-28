<!--
Sync Impact Report
- Version change: 1.1.0 → 1.2.0 (MINOR: expanded Principles II and III, feature 015)
- Modified principles:
  - II. Local-First and Private by Default (review comments may be read from GitHub or Bitbucket on request)
  - III. No Secrets in Packs (a profile of a person may exist, only outside packs)
- Added sections: none
- Removed sections: none
- Templates: no template change required (plan template reads the Constitution Check at run time)
- Follow-up TODOs: none
-->

# ragpack Constitution

## Core Principles

### I. Spec First
Every feature starts as a Spec Kit feature in `specs/<NNN-name>/` (`spec.md` → `plan.md` → `tasks.md`) before code is written. The approved spec is the single source of truth; an approved plan is carried out as written.

### II. Local-First and Private by Default
ragpack runs on the user's machine against a local repository folder.

- Every tool ragpack needs at run time (the gitleaks, OSV-scanner and Semgrep scanners, and the local ONNX embedding model) MUST be bundled at install time. Nothing is downloaded at run time.
- ragpack runs as an MCP server. By default the connected agent's model does the synthesis; ragpack itself does deterministic work only.
- An own language model (a remote API or a local Ollama model) MUST be used only when the user configures it, and the provider used MUST be named in the pack manifest.
- Any content returned to an agent or sent to a model MUST be secret-redacted first.
- Review comments MAY be read from GitHub or Bitbucket, only when the user asks for it and with the user's own token. Nothing is sent there except the requests that read them.
- Source code, packs and scan results never leave the machine except through these configured paths or an explicit user publish.

### III. No Secrets in Packs
A pack never contains credentials, tokens, private keys or personal data from the scanned repository. Secrets found during scanning are reported by location and type only, never by value. Files ignored by `.gitignore` and known secret files (`.env`, key stores) are excluded by default.

A profile of a person who works on the repository MAY exist, only outside packs in ragpack's own data folder and only when the user asks for that person. It never enters a pack, a write-back or an export, and never holds working hours, output or a ranking.

### IV. Standard, Reproducible Output
A RAG Pack follows one documented, versioned format. The same repository revision and settings produce the same pack structure. Every generated claim cites the files it came from, and content without evidence is labeled as inferred.

### V. Simplicity
Prefer the standard library and existing tools (for example gitleaks, OSV-scanner, Semgrep) over custom code. Functions are small and single-purpose (at most 50 lines). No speculative abstractions: add a provider, language or output format only when a spec asks for it.

### VI. Agent-First Output
The primary reader of a pack is an AI agent; humans are secondary readers. Pack content MUST be machine-readable first: Markdown documents with YAML frontmatter, JSONL chunks, JSON findings and an `llms.txt`. A format choice that helps human reading MUST NOT make agent reading harder.

## Quality Gates

- Tracked files (code, docs, tests, commit messages) are written in English.
- Core features ship with unit tests for success and failure paths. Tests run offline, with model and network calls mocked.
- Pack quality is measured, not assumed: each release reports a QA-based score on a fixed set of sample repositories (see `specs/001-ragpack-core/spec.md`).
- Tracked files contain no drive letters, home directories, usernames, real emails or tokens.
- Documentation: `README.md` stays short (what ragpack is, install, first scan, connect MCP, link to `docs/`). Full documentation lives in `docs/`. Each feature updates its own `docs/` pages in the same change as its code.

## Development Workflow

- Branch per feature, named after its spec folder.
- Commit and push only when the user asks.
- The user names release versions; agents never raise a version on their own.

## Governance

This constitution supersedes other practices in this repository. An amendment updates this file, its version and its date, and any spec or doc it affects, in the same change. Versions follow semantic versioning: MAJOR for removed or redefined principles, MINOR for added principles or materially expanded guidance, PATCH for wording fixes. Every `plan.md` includes a Constitution Check against the current version.

**Version**: 1.2.0 | **Ratified**: 2026-12-17 | **Last Amended**: 2026-12-28
