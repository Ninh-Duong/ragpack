# ragpack: agent guide

ragpack scans a target repository and produces a standardized **RAG Pack**: a knowledge pack that explains what the repository does, how to use and run it, and its security posture. The pack is ready for retrieval by AI agents, for humans as docs, and optionally for writing back to the scanned repository. The name means RAG + pack.

## How to work here

- **Talk to the user in Vietnamese.** Keep every tracked file (code, docs, tests, commits) in English.
- Before building, list the options and diagrams for the user to choose from.
- Follow the constitution: [.specify/memory/constitution.md](.specify/memory/constitution.md).
- Use Spec Kit for every feature: `/speckit-specify` → `/speckit-clarify` → `/speckit-plan` → `/speckit-tasks` → `/speckit-implement`. Feature folders live in `specs/<NNN-name>/`.
- Commit and push only when the user asks.

## Current state

- The repository holds only Spec Kit setup and the first spec. There is no code yet.
- First feature: [specs/001-ragpack-core/spec.md](specs/001-ragpack-core/spec.md), in Draft. It records the original idea, the prior art, the benchmarks and the open questions.
- Next step: `/speckit-clarify` on that spec. Resolve its `[NEEDS CLARIFICATION]` markers with the user, then run `/speckit-plan`.

## Background

The idea came from work on batonworks, a sibling project: an MCP hub with source, Jira, logs, PR and SQL children, and a shared knowledge base. ragpack is deliberately standalone. Later, batonworks may read ragpack output through its knowledge-base tools, but ragpack must not depend on batonworks.
