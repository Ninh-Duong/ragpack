# Implementation Plan: One-click scan with an AI agent

**Branch**: `009-one-click-agent-scan` | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/009-one-click-agent-scan/spec.md`

**Status**: Approved (2026-12-25)

## Summary

ragpack already writes documents with an own model: it collects redacted code, asks the model for text, checks the citations and saves the document (`llm.generate`). This feature adds Claude Code as one more source of that text. ragpack starts the user's installed `claude` once per document with every tool switched off, sends the prompt on stdin and saves the answer itself. The app gains a writer choice on New scan, live progress per document, and a Write documents button. The trials behind these decisions are in [research.md](research.md).

## Technical Context

**Language/Version**: Python ≥ 3.11 (core), TypeScript 5 (app)

**Primary Dependencies**: unchanged; standard library `subprocess`, `ctypes`, `concurrent.futures`

**Storage**: `settings.json` gains `writer`; manifest document entries and frontmatter gain `writer` (pack format 1.4, additive)

**Testing**: pytest, offline, with a fake `claude` executable; one manual run with the real one ([quickstart.md](quickstart.md))

**Target Platform**: Windows 10+ first; the core also runs on Linux in CI

**Project Type**: CLI + MCP server + desktop app

**Performance Goals**: up to 3 documents at a time; agent processes gone within 5 s of a cancel

**Constraints**: functions ≤ 50 lines; the agent's configuration is never edited; the scan result never depends on the writer

**Scale/Scope**: 1 new module (`writers.py`); changes in `llm.py`, `settings.py`, `cli.py`, `pack.py`; app screens `scan.ts`, `pack.ts`, `settings.ts`

## Constitution Check

Constitution v1.1.0.

| Principle | Check | Result |
|---|---|---|
| I. Spec First | Spec approved 2026-12-25; no code before this plan is approved | Pass |
| II. Local-first | Nothing is sent before the user chooses a writer; the manifest names it; nothing is downloaded | Pass |
| III. No secrets in packs | Prompts are built from `read_file` output (redacted); `write_doc` redacts again | Pass |
| IV. Standard output | Format 1.4 is additive; older packs load | Pass |
| V. Simplicity | Reuses `llm.generate`; no MCP session, no agent framework, no new dependency | Pass |
| VI. Agent-first | One JSON line per event; documents keep the same checks | Pass |
| Quality gates | English, offline tests for success and failure, docs in the same change | Pass |

## System Architecture & Data Flow

```mermaid
sequenceDiagram
  participant U as User
  participant A as App
  participant R as ragpack scan
  participant C as claude (no tools)
  participant P as Pack
  U->>A: Start scan (folder, profile, writer)
  A->>R: scan --writer claude-code --progress
  R->>P: deterministic scan
  R-->>A: stage lines, then the pack path
  loop each pending or stale document, up to 3 at a time
    R->>C: prompt with redacted code on stdin
    C-->>R: document text
    R->>P: write_doc (citation and diagram checks)
    R-->>A: document written or failed
  end
  R->>P: rebuild the search index
  R-->>A: summary
```

### Design decisions

1. **Text in, text out.** `claude -p` runs with `--tools ""`, `--strict-mcp-config`, `--setting-sources ""`, `--disable-slash-commands` and `--no-session-persistence`, in an empty temporary folder. The agent has no tool at all, which is stricter than NFR-001 asks. ragpack saves the document, so a claim of success without a saved document cannot happen (FR-009).
2. **`writers.py`.** A table of writers, each with `id`, `name`, `state()` and `complete(prompt)`. A new agent is one more entry (FR-002). `llm.complete` calls it for `claude-code`.
3. **State.** Claude Code is `not-found` when no `claude` is on `PATH` or in the known install folders, and `not-configured` when `claude auth status` exits 1; otherwise `ready`. Account details in that output are never stored, printed or logged. The own model is `ready` when Settings names a provider (and, for the Claude API, a key).
4. **Writer setting.** `settings.writer` is empty until a choice is made. Empty keeps today's behaviour: the own model when one is configured, otherwise none. The app saves the choice when a scan starts.
5. **Run loop.** `llm.generate` gains an `on_event` callback and a pool of 3 workers. An answer with invalid citations is retried once with the errors, as today.
6. **Time limits.** ragpack reads the agent's event stream. A document fails after 120 s without any event, or after 10 minutes in total. A plain timeout is not enough: healthy answers for a large module took 109 to 187 s, and one run passed 250 s.
7. **Effort.** Claude Code runs with `--effort low`: on the same large prompt it was faster than the default effort (109 s against 125 to 144 s) and passed the checks on the first answer. The model is the user's own default.
8. **Mermaid labels are not citations.** `check_citations` skips Mermaid blocks. Today it reads a node such as `A["scripts/run.ps1"]` as a citation of a missing file and rejects a valid document; this happened in a trial.
9. **Stop or continue.** Signed out, usage limit reached, or program missing stops the run: the remaining documents are reported as not attempted with that reason. A timeout, an empty answer or bad citations fails only that document.
10. **Cancel.** The app kills `ragpack.exe`; on Windows that alone leaves children running. Each `claude` process therefore joins a kill-on-close job object owned by ragpack, so Windows ends the whole tree. Other platforms use a process group and a termination handler. After a cancel the app runs `ragpack index`, so finished documents are searchable.
11. **One run per pack.** A non-blocking lock on the pack refuses a second run with a clear message.
12. **Context size.** Own models keep 60,000 characters per prompt. Claude Code gets up to 400,000 (40,000 per file), because large modules are poorly served by 60,000. Files left out are named in the prompt, so the document can say what it did not cover.
13. **Writer per document.** `write_doc` stores `writer` on the document entry, and a rescan carries it over (FR-014).

## Data Models & Interface Contracts

See [data-model.md](data-model.md) and [contracts/cli.md](contracts/cli.md).

## App Changes

| Screen | Change |
|---|---|
| New scan | "Who writes the documents?" radio cards: Claude Code, Own model, Scan only. Each shows its state and next step; the last choice is preselected. A note says that redacted code goes to the provider and uses the user's plan. |
| New scan, progress | After the scan stages: "Writing documents 3 of 21", the documents in progress, then a result per document |
| Pack | **Write documents (n)** when documents are unwritten or stale; "Not written" replaces "Pending" when nothing runs |
| Settings | The own-model text no longer says that a connected agent is needed |

The app still starts only the bundled `ragpack.exe`; the Tauri permissions do not change.

## Phased Implementation Strategy

1. **Foundation**: contracts, `settings.writer`, `writers.py` with state detection and the job object, fake `claude` for tests.
2. **Core** (US1, US2): `generate` events, pool, stop rules; `scan --writer`, `generate --writer`, `writers`; format 1.4.
3. **App** (US1 to US3): writer choice, progress, Write documents, labels. Depends only on the contract, so it runs in parallel with phase 2.
4. **Integration**: installer build, the manual run in quickstart, docs pages.

Work split for parallel agents: one on phase 2 (Python), one on phase 3 (TypeScript), after phase 1 is merged into the branch. They share no files.

## Risks & Mitigation

| Risk | Mitigation |
|---|---|
| A Claude Code update changes a flag or its output | Read only the result event and the fact that events arrive; an unknown flag gives a clear error with the version; the flags live in one place |
| Very large modules do not fit in one prompt | Files ranked by importance; left-out files are named; a user can still have a connected agent write that document through MCP |
| Usage limit reached during a long run | Stop with the reason; Write documents continues with what is left |
| Repository text tries to instruct the agent | No tools, empty folder; the answer is only saved as a document after redaction and checks |
| A full run takes long: about 2 to 3 minutes per large document | Three at a time; progress per document; cancel keeps what is done |
| Cost surprises | The number of documents is shown before and during the run; the scan-only choice stays available |

## Complexity Tracking

No constitution violations. The job object needs about 25 lines of `ctypes`; the alternative (leaving agents running after a cancel) breaks FR-008.
