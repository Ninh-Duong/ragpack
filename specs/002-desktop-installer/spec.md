# Feature Specification: ragpack desktop app and installer

**Feature Branch**: `002-desktop-installer`

**Created**: 2026-12-18

**Status**: Draft

**Input**: User description: "A fully packaged ragpack product for Windows first, architecture kept cross-platform. An installer installs everything needed before first run: the ragpack core, the security scanners and the local embedding model; nothing is downloaded at run time. A desktop app lets the user pick a repository folder and a scan profile and run the scan, browse the resulting pack, register the ragpack MCP server in one click for Claude, Codex and Antigravity, manage several scanned repositories and rescan them, and optionally configure ragpack's own model. Depends on feature 001-ragpack-core."

## Context

Feature 001 builds the ragpack core: the scan, the RAG Pack format, the MCP server and the CLI. It assumes its tools are already present on the machine. This feature turns the core into a product a developer installs once and uses without setup: one installer, one desktop app, and one click to connect their AI agents.

## Clarifications

### Session 2026-12-23 (autonomous)

Answered with the recommended option; the user asked for no confirmations.

- Q: Where does a scan write documents with the own model? → A: In the `ragpack scan` command (CLI layer), after the deterministic scan: when `settings.json` has `provider` other than `none`, it writes the pending documents with the configured provider, model and Ollama URL, then rebuilds the index. The deterministic scan itself is unchanged, so packs stay reproducible.
- Q: How is this stage shown? → A: With `--progress` a `write docs` stage line follows `done`; the summary gains `documents` (one result per document) and `pending` lists only documents still unwritten.
- Q: What happens when the model fails (Ollama not running, refusal, API error)? → A: Each document reports its error in `documents`; the scan still exits 0 and the deterministic parts stay written (acceptance scenario 2).
- Q: Can a scan skip the model when one is configured? → A: Yes, `--no-generate`, for example to compare packs from app and CLI (SC-004) or to scan offline.
- Q: Which provider and model do `ragpack generate` and `ragpack eval` use? → A: Flags first (`--provider`, `--model`, `--ollama-url`), then the saved settings; the saved model applies only to the saved provider; without settings the provider is `claude`.
- Q: Is the theme a sidecar setting? → A: No. The app keeps the theme in its own `localStorage`; the unused `theme` key is removed from `settings.json` and ignored when found in older files.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Install once, ready to run (Priority: P1)

A developer runs the installer on a Windows machine. When it finishes, the desktop app, the command line tool, the MCP server, the security scanners and the embedding model are all present. The first scan works with the network disconnected.

**Why this priority**: Every other story needs a working installation; the constitution forbids downloads at run time.

**Independent Test**: Install on a clean Windows machine, disconnect the network, open the app and scan a sample repository; check that every check runs and none is reported as skipped for a missing tool.

**Acceptance Scenarios**:

1. **Given** a clean Windows machine, **When** the user runs the installer with default options, **Then** the app, the command line tool, the MCP server, the scanners and the embedding model are installed, and a Start menu entry opens the app.
2. **Given** an installed ragpack and no network, **When** the user scans a repository, **Then** the scan completes and no component tries to download anything.
3. **Given** an installed ragpack, **When** the user uninstalls it, **Then** program files are removed, and scanned repositories and their packs are left untouched.

---

### User Story 2 - Scan a repository from the app (Priority: P1)

The developer opens the app, picks a local repository folder, chooses a scan profile (quick, standard or deep, each showing its time budget and size limits) and starts the scan. The app shows progress by stage and ends with a summary: documents written, findings by severity, checks skipped, and documents still waiting for a model.

**Why this priority**: Scanning is the core action; the app's value is making it one step.

**Independent Test**: Scan a sample repository from the app with each profile, and check that progress, the final summary and the pack on disk match a scan run from the command line with the same profile.

**Acceptance Scenarios**:

1. **Given** the app is open, **When** the user picks a folder that is not a git repository, **Then** the app explains why it cannot be scanned and does not start.
2. **Given** a scan in progress, **When** the user cancels it, **Then** the scan stops, partial output is marked incomplete, and the app returns to a ready state.
3. **Given** a scan that exceeds its profile's time budget, **When** the budget is reached, **Then** the app reports what was not covered.

---

### User Story 3 - Connect AI agents in one click (Priority: P1)

The developer clicks "Connect" for Claude (Claude Code and Claude Desktop), Codex or Antigravity. The app adds the ragpack MCP server to that client's configuration, keeps the client's other settings, and tells the developer to restart the client if needed.

**Why this priority**: By default the connected agent writes the pack's documents, so connecting an agent is part of the core flow.

**Independent Test**: For each supported client, connect from the app, then open the client and check that the ragpack tools are listed; disconnect and check that they are gone and other servers are unchanged.

**Acceptance Scenarios**:

1. **Given** a supported client is installed, **When** the user clicks Connect, **Then** its configuration gains a ragpack MCP entry, a backup of the previous configuration is kept, and other entries are unchanged.
2. **Given** a supported client is not installed, **When** the app lists clients, **Then** that client shows as not found and Connect is disabled.
3. **Given** a connected client, **When** the user clicks Disconnect, **Then** only the ragpack entry is removed.
4. **Given** a client configuration file that cannot be parsed, **When** the user clicks Connect, **Then** the app changes nothing and shows the file path and the reason.

---

### User Story 4 - Browse a pack (Priority: P2)

The developer opens a scanned repository in the app and browses its pack: the documents with rendered Mermaid diagrams, the annotated folder tree, the security findings by severity, and the evaluation score with failed questions. Each citation opens the cited file location.

**Why this priority**: Agents are the primary readers, but the developer needs to check what the agent will read.

**Independent Test**: Open a sample pack in the app and check that every document, diagram, finding and score from the pack files is shown, and that a citation opens the right file and line.

**Acceptance Scenarios**:

1. **Given** a pack, **When** the user opens it, **Then** each document is shown with diagrams rendered and statements labeled inferred are visibly marked.
2. **Given** a diagram that fails to render, **When** it is shown, **Then** the app shows its source text and an error note instead of a blank area.

---

### User Story 5 - Manage several repositories (Priority: P2)

The developer sees a list of every repository they have scanned, with its last scan time, profile, revision, and whether the code has changed since. They rescan a changed repository with one click, or remove it from the list.

**Why this priority**: Developers work across several repositories; stale packs mislead agents.

**Independent Test**: Scan two sample repositories, change a file in one, and check that only that one is shown as changed and that a rescan clears the flag.

**Acceptance Scenarios**:

1. **Given** two scanned repositories, **When** one gets a new commit or uncommitted change, **Then** the list marks it as changed.
2. **Given** a repository folder that was moved or deleted, **When** the list loads, **Then** that entry is marked missing and the app offers to locate or remove it.
3. **Given** the user removes a repository from the list, **When** asked whether to delete its pack, **Then** the pack is deleted only if the user confirms.

---

### User Story 6 - Configure ragpack's own model (Priority: P3)

The developer who works without an agent opens settings and configures ragpack's own model: a Claude API key, or a local Ollama model. Scans then also write the documents that need a model.

**Why this priority**: The default flow uses the connected agent; this option serves developers who want a pack without one.

**Independent Test**: Configure each provider, run a scan, and check that documents are written and the manifest names the provider; remove the configuration and check that scans no longer call any model.

**Acceptance Scenarios**:

1. **Given** the user enters a Claude API key, **When** it is saved, **Then** it is stored in the operating system's credential store, never in a plain file, and the app shows only its last four characters.
2. **Given** an Ollama model is selected but Ollama is not running, **When** a scan starts, **Then** the app reports the problem and still writes the deterministic parts.

### Edge Cases

- Installing without administrator rights: the installer offers a per-user install.
- Installing over an older version: settings and the repository list are kept.
- Antivirus software quarantining a bundled scanner: the scan reports that check as skipped with the reason.
- A repository on a network drive or with very long paths.
- Two scans started at once on the same repository: the second is refused until the first ends.
- A client configuration changed by the user while the app is open.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The installer MUST install the desktop app, the command line tool, the MCP server, the three security scanners and the embedding model, so that no component downloads anything at run time.
- **FR-002**: The installer MUST support a per-user install without administrator rights.
- **FR-003**: Uninstalling MUST remove program files and keep scanned repositories and packs.
- **FR-004**: Upgrading MUST keep settings and the repository list.
- **FR-005**: The app MUST let the user pick a local repository folder and a scan profile, showing each profile's time budget and size limits before the scan starts.
- **FR-006**: The app MUST show scan progress by stage, allow cancelling, and show a final summary (documents written, findings by severity, checks skipped, documents waiting for a model).
- **FR-007**: The app MUST connect and disconnect the ragpack MCP server for Claude Code, Claude Desktop, Codex and Antigravity, editing only the ragpack entry and keeping a backup of each configuration it changes.
- **FR-008**: The app MUST show each supported client as connected, not connected or not found.
- **FR-009**: The app MUST display a pack's documents with rendered diagrams, the folder tree, findings by severity and the evaluation report, and open cited file locations.
- **FR-010**: The app MUST list scanned repositories with last scan time, profile, revision and changed, missing or up-to-date status, and support rescan and removal.
- **FR-011**: The app MUST let the user configure ragpack's own model (Claude API key or a local Ollama model) and store secrets only in the operating system's credential store.
- **FR-012**: The app MUST run the scan through the same core as the command line tool, so the same folder and profile produce the same pack.
- **FR-013**: The app interface and all documentation MUST be in English.
- **FR-014**: The app MUST meet accessibility basics: full keyboard use, visible focus, readable contrast in light and dark themes, and screen-reader labels on controls.
- **FR-015**: The product MUST be built so that macOS and Linux builds can be added later without changing the core; only Windows is shipped in this feature.

### Key Entities

- **Installation**: the installed product, its version and install scope (per-user or machine).
- **Repository entry**: a scanned repository in the app's list: folder path, last revision, last scan time, profile, status, pack location.
- **Client connection**: a supported AI client, its configuration file location and its connection status.
- **Model setting**: the optional own model: provider, model name, and a reference to the stored secret.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a clean Windows machine, a developer goes from running the installer to a finished first scan in under 10 minutes, with no extra downloads or manual steps.
- **SC-002**: Connecting a supported AI client takes one click plus at most one client restart, and the client then lists the ragpack tools in 100% of test runs.
- **SC-003**: Connecting or disconnecting never changes any other entry in a client's configuration, verified on configurations with several existing servers.
- **SC-004**: A scan started from the app produces the same pack structure as one started from the command line with the same folder and profile.
- **SC-005**: The app shows a repository as changed within 1 minute of a commit or file change in it while the app is open.
- **SC-006**: No secret (API key or token) is found in any file the app or installer writes, checked by scanning the install and data folders.
- **SC-007**: All main flows (install, scan, connect, browse, manage, configure model) can be completed with the keyboard alone.

## Assumptions

- Depends on feature 001-ragpack-core for the scan, pack format, MCP server and command line tool.
- The user has chosen the delivery technology: a Tauri desktop shell with the Python core packaged as a sidecar executable; the plan confirms the details.
- Windows 10 and 11 on x64 are the supported platforms for this feature.
- Client configuration locations are those documented by each client at plan time; the plan records them.
- Code signing of the installer is desirable; whether a signing certificate is available is decided in the plan, and an unsigned build is acceptable for early testing.
- Packs are stored by default in a ragpack data folder in the user's profile, not inside the scanned repository; writing into the repository happens only through feature 001's write-back patch.
