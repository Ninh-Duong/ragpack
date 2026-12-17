# ragpack Constitution

## Core Principles

### I. Spec First
Every feature starts as a Spec Kit feature in `specs/<NNN-name>/` (`spec.md` → `plan.md` → `tasks.md`) before code is written. The approved spec is the single source of truth; an approved plan is carried out as written.

### II. Local-First and Private by Default
ragpack runs on the user's machine against a local path or a cloned repository. Source code, packs and scan results never leave the machine unless the user explicitly configures a remote model or publishes the output. Any network use (model provider, GitHub API) is opt-in and named in the output.

### III. No Secrets in Packs
A pack never contains credentials, tokens, private keys or personal data from the scanned repository. Secrets found during scanning are reported by location and type only, never by value. Files ignored by `.gitignore` and known secret files (`.env`, key stores) are excluded by default.

### IV. Standard, Reproducible Output
A RAG Pack follows one documented, versioned format. The same repository revision and settings produce the same pack structure. Every generated claim cites the files it came from, and content without evidence is labeled as inferred.

### V. Simplicity
Prefer the standard library and existing tools (for example gitleaks, OSV-scanner, Semgrep) over custom code. Functions are small and single-purpose (at most 50 lines). No speculative abstractions: add a provider, language or output format only when a spec asks for it.

## Quality Gates

- Tracked files (code, docs, tests, commit messages) are written in English.
- Core features ship with unit tests for success and failure paths. Tests run offline, with model and network calls mocked.
- Pack quality is measured, not assumed: each release reports a QA-based score on a fixed set of sample repositories (see `specs/001-ragpack-core/spec.md`).
- Tracked files contain no drive letters, home directories, usernames, real emails or tokens.

## Development Workflow

- Branch per feature, named after its spec folder.
- Commit and push only when the user asks.
- The user names release versions; agents never raise a version on their own.

## Governance

This constitution supersedes other practices in this repository. An amendment updates this file, its version and its date, and any spec or doc it affects, in the same change.

**Version**: 1.0.0 | **Ratified**: 2026-12-17 | **Last Amended**: 2026-12-17
