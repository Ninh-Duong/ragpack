# Feature Specification: One-click scan with an AI agent

**Feature Branch**: `009-one-click-agent-scan`

**Created**: 2026-12-25

**Status**: Implemented (approved 2026-12-25)

**Input**: User description: "When I press the scan button it should run everything by itself: let me choose which AI agent writes the documents, click, and it does the work automatically."

## Executive Summary

A scan from the desktop app ends with most documents "Pending". To get them written, the user must open the Agents screen, connect a client, restart it, open a chat and type a request. Nothing in the app says that "Pending" means "waiting for you", so the product looks unfinished after a successful scan.

This feature makes the scan button do the whole job. The user picks who writes the documents on the New scan screen, clicks **Start scan** once, and the app scans, has the chosen agent write every pending document, rebuilds the search index and reports the result for each document.

```mermaid
flowchart LR
  A["Pick folder, profile and agent"] --> B["Start scan"]
  B --> C["Scan (local)"]
  C --> D{"Agent chosen?"}
  D -- "yes" --> E["Agent writes each document"]
  E --> F["Rebuild search index"]
  F --> G["Result per document"]
  D -- "scan only" --> H["Documents marked Not written, with a Write documents button"]
  H --> E
```

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Scan and write in one click (Priority: P1)

The user picks a repository, a profile and "Claude Code", and clicks Start scan. The app shows the scan stages, then "Writing documents 3 of 21: architecture", and finishes with a pack whose documents are written.

**Why this priority**: It is the request itself, and it removes every manual step between a scan and a usable pack.

**Independent Test**: With Claude Code installed and signed in, and ragpack not connected on the Agents screen, scan a sample repository with one click. Every document ends as written or failed with a reason, and a search returns text from a written document.

**Acceptance Scenarios**:

1. **Given** an available agent is selected, **When** the user clicks Start scan, **Then** scanning, writing and indexing run without another click, a typed prompt or a client restart.
2. **Given** documents are being written, **When** one finishes, **Then** the app shows it as written and updates the count.
3. **Given** the user chose an agent before, **When** the New scan screen opens again, **Then** that agent is preselected.
4. **Given** a rescan where some documents are still fresh, **When** writing runs, **Then** only pending and stale documents are written.

---

### User Story 2 - Know which agents can be used (Priority: P1)

The New scan screen lists the writers: supported agents, the user's own model, and "Scan only". Each shows whether it is ready, and if not, what to do.

**Why this priority**: A one-click flow that fails late because the agent is missing or signed out is worse than today's flow.

**Independent Test**: Open the screen with the agent installed, not installed and signed out; check the state shown and that an unusable agent cannot be started.

**Acceptance Scenarios**:

1. **Given** an agent is not installed, **When** the screen opens, **Then** it is shown as not found, cannot be selected, and says how to get it.
2. **Given** an agent is selected, **When** the user looks at the choice, **Then** the app says that redacted code is sent to that agent's provider and that the user's plan or key is charged.
3. **Given** the agent turns out to be signed out, **When** writing starts, **Then** it stops at once with that reason, and the finished scan is kept.

---

### User Story 3 - Write documents for an existing pack (Priority: P2)

For a pack with unwritten or stale documents, the user clicks **Write documents** on the pack screen. The same button continues after a cancelled or partly failed run.

**Why this priority**: Packs scanned earlier need a way forward, and long runs need a way to continue.

**Independent Test**: Open a pack with unwritten documents, click Write documents, cancel after two, click again: the two are kept and only the rest are written.

**Acceptance Scenarios**:

1. **Given** a pack with unwritten documents, **When** the user clicks Write documents, **Then** the chosen agent writes them with the same progress as in a scan.
2. **Given** a run is in progress, **When** the user cancels, **Then** the agent stops, no process stays behind, and finished documents are kept and searchable.
3. **Given** a document is not written and nothing is running, **When** the pack screen shows it, **Then** its label says "Not written" instead of "Pending".

### Edge Cases

- The usage limit is reached halfway: writing stops with that reason; finished documents are kept, and Write documents continues later.
- The agent returns invalid citations: it gets the errors to fix; if it still fails, that document is failed and the others go on.
- The agent says it is done but a document was not saved: the result comes from the pack, so the document counts as not written.
- The agent hangs: a time limit per document stops it and the run goes on.
- The app is closed while writing: the agent is stopped and the pack stays valid.
- Another scan or write is already running for the same pack: a second one is refused with a message.
- Text in the scanned repository contains instructions aimed at the agent: the agent can only use ragpack's own tools, so it cannot run commands or change files.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The New scan screen MUST let the user choose the writer: a supported agent, the user's own model (Claude API or Ollama, as configured in Settings), or "Scan only".
- **FR-002**: The first supported agent MUST be Claude Code. Adding another agent MUST NOT need a change to the scan flow.
- **FR-003**: The app MUST show for each writer whether it is ready, not found or not configured, and the next step when it is not ready.
- **FR-004**: One click on Start scan MUST run the scan, write every pending and stale document with the chosen writer, and rebuild the search index.
- **FR-005**: The flow MUST NOT require ragpack to be connected on the Agents screen, and MUST NOT change the agent's own configuration files.
- **FR-006**: Before any choice is made, no agent MUST be used; the app remembers the last choice and shows it before each start.
- **FR-007**: The app MUST show the current document, the count, and the result of each document (written, or failed with a reason).
- **FR-008**: The user MUST be able to cancel. Cancelling MUST stop the agent and everything it started, and keep finished documents.
- **FR-009**: The result of each document MUST be read from the pack, not from what the agent says.
- **FR-010**: A failed agent run MUST NOT fail or undo the scan.
- **FR-011**: The pack screen MUST offer Write documents when any document is unwritten or stale.
- **FR-012**: The app MUST show "Not written" for unwritten documents when no run is in progress.
- **FR-013**: The same flow MUST be available from the command line.
- **FR-014**: The manifest MUST name the agent that wrote each document.
- **FR-015**: Documents written by an agent MUST pass the same citation and diagram checks as today.

### Key Entities

- **Writer**: who writes the documents: name, kind (agent, own model, none), state and next step.
- **Write run**: one pass over the pending and stale documents of a pack: writer, progress, result per document.

## Non-Functional Requirements

- **NFR-001 (Security)**: During a run the agent MUST have only ragpack's tools: no shell, no direct file access, no web access and no other connected servers. It therefore sees only redacted text.
- **NFR-002 (Privacy)**: Repository text goes only to the provider of the writer the user chose (Constitution II).
- **NFR-003 (Cost)**: The user MUST see the number of documents being written, and every run MUST have a time limit per document.
- **NFR-004 (Performance)**: Independent documents SHOULD be written in parallel within a safe limit.
- **NFR-005 (Accessibility)**: The choice, progress and results MUST work with the keyboard and a screen reader.
- **NFR-006 (Platform)**: Windows first; nothing in the flow may prevent other platforms later.

## Non-Goals

- Installing an agent or signing in to it for the user.
- Bundling a language model with the installer.
- Codex, Gemini and other agents in the first version.
- Writing documents automatically when the repository changes.

## Success Criteria *(mandatory)*

- **SC-001**: From the New scan screen, a user with Claude Code signed in gets a fully processed pack with one click after choosing folder, profile and agent.
- **SC-002**: On the sample repository, at least 95% of documents are written without a manual retry.
- **SC-003**: After a cancel, no agent process is left within 5 seconds, and every finished document is kept.
- **SC-004**: The agent's own configuration files are byte-for-byte unchanged by a run, apart from changes the agent makes itself.

## Acceptance Criteria

- [x] AC-1: Writer choice with state and next step; last choice remembered; no agent used before a choice (FR-001, FR-003, FR-006).
- [x] AC-2: One click scans, writes and indexes with Claude Code, without a connection on the Agents screen (FR-002, FR-004, FR-005).
- [x] AC-3: Progress and a result per document, taken from the pack (FR-007, FR-009).
- [x] AC-4: Cancel, usage limit, sign-out and time limit keep the scan and finished documents (FR-008, FR-010).
- [x] AC-5: Write documents continues an existing pack; the "Not written" label is shown (FR-011, FR-012).
- [x] AC-6: The command line runs the same flow; the manifest names the writer; the checks apply (FR-013 to FR-015).
- [x] AC-7: A test shows that the agent has no tools other than ragpack's (NFR-001).

## Assumptions

- Claude Code can be run unattended with only ragpack's tools. The plan must prove this with a trial before anything is built.
- The user has installed Claude Code and signed in to it.
- A run uses the user's normal Claude Code allowance; ragpack cannot predict the exact cost.
