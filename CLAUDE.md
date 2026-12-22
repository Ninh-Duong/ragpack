# ragpack: agent guide

ragpack scans a target repository and produces a standardized **RAG Pack**: a knowledge pack that explains what the repository does, how to use and run it, and its security posture. The pack is ready for retrieval by AI agents, for humans as docs, and optionally for writing back to the scanned repository. The name means RAG + pack.

## How to work here

- **Talk to the user in Vietnamese.** Keep every tracked file (code, docs, tests, commits) in English.
- Before building, list the options and diagrams for the user to choose from.
- Follow the constitution: [.specify/memory/constitution.md](.specify/memory/constitution.md).
- Use Spec Kit for every feature: `/speckit-specify` → `/speckit-clarify` → `/speckit-plan` → `/speckit-tasks` → `/speckit-implement`. Feature folders live in `specs/<NNN-name>/`.
- Commit and push only when the user asks.

## Current state

- Feature 001 (core) is implemented in `src/ragpack/` with tests in `tests/`: scan → RAG Pack, MCP server, CLI, security, retrieval, self-evaluation, write-back. Docs in `docs/`. Spec, plan and tasks: [specs/001-ragpack-core/](specs/001-ragpack-core/).
- Feature 002 (desktop app + Windows installer, Tauri + Python sidecar) is specified and planned in [specs/002-desktop-installer/](specs/002-desktop-installer/); its Python sidecar commands come first, the Tauri shell needs a machine with Rust.
- Run `uv run pytest` before and after changes. Build-time assets (scanners, model, parsers) come from `scripts/fetch_assets.py` into the git-ignored `assets/`.
## Background

The idea came from work on batonworks, a sibling project: an MCP hub with source, Jira, logs, PR and SQL children, and a shared knowledge base. ragpack is deliberately standalone. Later, batonworks may read ragpack output through its knowledge-base tools, but ragpack must not depend on batonworks.
