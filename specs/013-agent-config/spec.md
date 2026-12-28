# Feature Specification: Choose the AI agent, its account, model and effort

**Feature Branch**: `013-agent-config`

**Created**: 2026-12-28

**Status**: Approved by the user on 2026-12-28

**Input**: User description: "Configure the AI agents: Claude Code, Antigravity and Codex, each with a profile that exists on this computer, a model and an effort. Choose the model before every scan, with the agent's usage shown; the AI Agents tab only holds the defaults. Show a percentage and a process log. Check the agents before the app loads, warn when the default agent cannot connect and show the error log."

## Executive Summary

Today only Claude Code can write documents, always with the default account, the default model and low effort. The user cannot see how much of the plan is left, how far a run is, or that an agent is signed out until a run fails.

With this feature the user chooses agent, account profile, model and effort before every run and sees the remaining usage next to the choice. A run shows a percentage and a process log. The app checks the agents when it starts. Antigravity and Codex are added only if a trial proves that all their tools can be turned off.

```mermaid
flowchart LR
  H["App start: check agents"] --> N["New scan or Write documents"]
  D["AI Agents tab: defaults"] --> N
  N --> C["Agent, profile, model, effort, documents"]
  U["Remaining usage and token estimate"] --> C
  C --> R["Run: percentage and process log"]
  R --> S["Result and tokens used"]
```

## Stages

| Stage | Content | Can ship alone |
|---|---|---|
| A | Everything below for Claude Code | Yes |
| B | Trial of Antigravity and Codex; report to the user | No product change |
| C | The agents that passed the trial | Yes |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Choose agent, account, model and effort for a run (Priority: P1)

Before every run the user sees and can change who writes and with what.

**Why this priority**: It is the request itself. The right model differs per repository and per remaining usage.

**Independent Test**: With two Claude Code profiles, start a run with the one that is not the default, another model and another effort. The manifest names that model and both profiles' settings files are unchanged.

**Acceptance Scenarios**:

1. **Given** saved defaults, **When** New scan or Write documents opens, **Then** agent, profile, model and effort are filled in from them and can be changed.
2. **Given** the user changed a value there, **When** the run starts, **Then** it uses the changed value and the saved default stays as it was.
3. **Given** a pack with unwritten documents, **When** the user clicks Write documents, **Then** the choice is shown first; nothing starts without a second click.
4. **Given** "Scan only", **When** it is selected, **Then** the agent fields disappear and the app says that no code leaves this computer.
5. **Given** a model name the agent does not accept, **When** the run starts, **Then** writing stops with "Choose another model" and the scan is kept.

---

### User Story 2 - Save defaults per agent (Priority: P1)

On the AI Agents tab the user sets the default agent, and for each agent the default profile, model and effort.

**Why this priority**: Without defaults every run needs all choices again.

**Independent Test**: Save defaults, restart the app and open New scan.

**Acceptance Scenarios**:

1. **Given** profiles on this computer, **When** the tab opens, **Then** each is listed by its folder name with "signed in" or "not signed in".
2. **Given** a profile in another folder, **When** the user enters its path, **Then** it can be used like the others.
3. **Given** a saved profile that no longer exists, **When** it would be used, **Then** the agent is shown as not configured; another account is never used instead.
4. **Given** a settings file of an earlier version, **When** the app starts, **Then** it still loads and the behaviour is as before: default account, default model, effort low.

---

### User Story 3 - See the remaining usage before choosing (Priority: P1)

Next to the choice the user sees what is left of the plan of that profile and an estimate of the run.

**Why this priority**: The user picks the model by the usage that is left.

**Independent Test**: Switch between two profiles and compare the values with the agent's own usage view.

**Acceptance Scenarios**:

1. **Given** a signed-in profile, **When** it is selected, **Then** each limit shows the percentage left and its reset in local time, with a Refresh button and the time of the last update.
2. **Given** a value the agent does not report, **When** usage is shown, **Then** it says "Unknown", never 0%.
3. **Given** usage is slow or fails, **When** the user clicks Start scan, **Then** the run starts anyway.
4. **Given** a limit is reached, **When** the choice is shown, **Then** a warning with the reset time appears and the user may still start.
5. **Given** a scanned repository, **When** documents are selected, **Then** an estimate of the input tokens is shown. A repository never scanned says "known after the scan".

---

### User Story 4 - Follow a run (Priority: P1)

A percentage shows how much is done and a process log shows what is happening.

**Why this priority**: A run can take many minutes and today looks frozen while the model works.

**Independent Test**: Run a scan with documents, one of which fails, and compare log and percentage with the result.

**Acceptance Scenarios**:

1. **Given** a run, **When** work is finished, **Then** the percentage grows, never falls, and reaches 100% only when the run ended successfully.
2. **Given** the app waits for the model, **When** nothing is finished, **Then** the waiting time is shown and the percentage stands still.
3. **Given** the log is open, **When** the user scrolls up, **Then** automatic scrolling pauses, and it resumes at the end of the log.
4. **Given** another screen is open, **When** the run goes on, **Then** the sidebar shows the percentage.
5. **Given** the run ended, failed or was cancelled, **When** the user looks at it, **Then** the log can still be read and copied.

---

### User Story 5 - Know at the start whether the agents work (Priority: P1)

The app checks ragpack and every agent when it starts and warns about the default agent.

**Why this priority**: A signed-out agent is found before the user prepares a run.

**Independent Test**: Start the app with no default agent, a signed-out default agent, a hanging agent and a deleted profile.

**Acceptance Scenarios**:

1. **Given** the app starts, **When** the checks run, **Then** each result appears as it arrives and the app opens by itself when all are done, or after 5 seconds with the rest going on in the background. "Open ragpack now" skips the wait.
2. **Given** no default agent, **When** the app is open, **Then** a banner says so and offers "Set up".
3. **Given** the default agent cannot connect, **When** the app is open, **Then** a banner names the agent and the reason, and AI Agents in the sidebar has a warning icon with a text for screen readers.
4. **Given** an agent failed its check, **When** its card is opened, **Then** the received error log is shown there with the failed step, exit code, time and how to fix it, plus "Copy log" and "Check again".
5. **Given** an agent that is not the default fails or is not installed, **When** the app is open, **Then** only its card says so.
6. **Given** every agent fails, **When** the app starts, **Then** it still opens. Only a broken ragpack core stops it.

---

### User Story 6 - Write only what is needed (Priority: P2)

The user picks which documents are written and sees what they cost.

**Why this priority**: Writing all documents of ragpack itself needs roughly 840,000 input tokens (estimate); pages for tests and specs are often not wanted.

**Independent Test**: Select two documents, run, and check that only these changed.

**Acceptance Scenarios**:

1. **Given** New scan or Write documents, **When** the list of documents opens, **Then** each has a checkbox and its token estimate; modules for tests, docs, specs and hidden folders are off by default.
2. **Given** a repository never scanned, **When** the run starts, **Then** those same defaults apply.
3. **Given** a written document, **When** the user clicks Rewrite on it, **Then** the choice is shown and only that document is written again; the old text stays until the new one passed its checks.
4. **Given** an answer with wrong citations, **When** it is corrected, **Then** the code is not sent a second time where the agent allows it.
5. **Given** a finished run, **When** the result is shown, **Then** it gives the tokens used, or "Unknown".

---

### User Story 7 - Antigravity and Codex (Priority: P2)

The user can choose these agents like Claude Code, if they can be used safely.

**Why this priority**: The user has several plans, but a repository can hold text that tries to command an agent.

**Independent Test**: The trial in "Gate for a new agent".

**Acceptance Scenarios**:

1. **Given** an agent passed the gate and the user saw the report, **When** it is added, **Then** all stories above work for it.
2. **Given** an agent failed the gate, **When** the feature ships, **Then** that agent is not offered as a writer.

### Edge Cases

- Two runs cannot start together, as today.
- The model list cannot be read: the user can type a model name.
- The chosen effort does not exist for the chosen model: the choice falls back to the nearest lower effort and says so.
- An API key is set in the environment while a profile was chosen: the profile is used, not the key.
- The agent signs out or reaches its limit during a run: writing stops with the reason, finished documents stay, and the user can continue with another agent or model.
- Very long repository, profile and model names; 960x640 window; 200% zoom.
- No documents to write, or all are deselected: the run is a scan only.

## Requirements *(mandatory)*

### Functional Requirements

**Choice and defaults**

- **FR-001**: New scan and Write documents MUST show agent, account profile, model and effort before every start. A change there MUST apply to that run only.
- **FR-002**: The AI Agents tab MUST save the default agent and, per agent, the default profile, model and effort. Connecting ragpack to an AI chat stays on that tab as a separate, optional part.
- **FR-003**: Profiles MUST be found on this computer and shown by folder name with their sign-in state. The user MUST be able to add a folder. ragpack MUST only test whether credential files exist, never read them.
- **FR-004**: An agent that allows one account only MUST show "Current account" without a choice.
- **FR-005**: Models and efforts MUST come from the agent where it can list them. For Claude Code the choices are Default, `opus`, `sonnet`, `haiku`, `fable` or a typed name, and `low` to `max`. Modes that start subagents or workflows MUST NOT be offered.
- **FR-006**: Without saved defaults, a run MUST behave as before: default account, default model, effort `low`.
- **FR-007**: When a profile was chosen, credentials from environment variables MUST NOT replace its account. A missing profile MUST NOT be replaced by another account.
- **FR-008**: The command line MUST offer the same choices, defaults and usage.

**Usage and cost**

- **FR-009**: Usage MUST show what is left per limit with its reset time, for the selected profile. It MUST be loaded on selection and on Refresh, not polled.
- **FR-010**: Reading usage MUST NOT start a model request. An agent version that cannot give usage without one MUST show "Unknown" and say which update is needed.
- **FR-011**: Usage MUST never block a start and MUST NOT be stored on disk or in a pack.
- **FR-012**: The app MUST show an estimate of input tokens for the selected documents and call it an estimate. It MUST NOT convert it into a percentage of a limit.
- **FR-013**: The user MUST be able to select the documents to write, also from the command line, and rewrite one document.
- **FR-014**: A correction MUST reuse the running session where the agent allows it, at most once per document.
- **FR-015**: The result and the manifest MUST give the tokens used per document when the agent reports them. No price and no account data.

**Progress**

- **FR-016**: The percentage MUST come from finished work, not from time. With documents, scanning is 0-30%, writing 30-97% and indexing 97-100%; scan only is 0-100%; Write documents is 0-97% and 97-100%.
- **FR-017**: The process log MUST show time, stage and step for files read, security checks, vectors and each document. It keeps at most 500 lines in memory and is not stored on disk.
- **FR-018**: The log MUST hold only relative paths, document ids, counts and fixed sentences: no file content, prompt, answer, secret or account data.

**Check at the start**

- **FR-019**: The check MUST cover: program found, version supported, default profile exists, signed in, default model listed (if the agent can list models), usage readable. It MUST NOT send a prompt to a model.
- **FR-020**: Warnings MUST follow User Story 5. A warning MUST disappear when a new check succeeds.
- **FR-021**: The check MUST run again on "Check again", after saving defaults and after a run that stopped because of the agent. There is no background polling.
- **FR-022**: The error log of the check MUST hide secrets, e-mail addresses, tokens and the home folder, hold at most 100 lines, name no environment variable values and never be stored on disk. The output of a sign-in check is shown as a state only. *(An exception to feature 009, which never shows agent output. Errors while writing keep their fixed sentences.)*

**Agents**

- **FR-023**: Antigravity and Codex MUST be added only after passing the gate below and after the user saw the report.
- **FR-024**: The app MUST name the provider that receives the redacted code for the selected agent.

*Amended rules of feature 009: FR-006 (the last choice is remembered) becomes the saved default agent; Write documents no longer starts at once.*

### Gate for a new agent

Each agent is tried with its real program, a harmless prompt and a sample repository. The trial uses the user's quota, so the user is asked first. All four must hold:

1. No tool is available to the model. Requests to read a bait file, run a command, write a file and open an address have no effect and produce no tool event. A tool that is visible but refused counts as failed.
2. The user's servers, plugins and hooks are not loaded and the agent's settings files stay byte-for-byte the same.
3. When ragpack is ended, no process of the agent is left after 5 seconds.
4. A prompt of 250,000 characters arrives complete and the document passes the citation checks.

### Key Entities

- **Agent settings**: per agent the default profile, model and effort; plus the default agent.
- **Profile**: a folder with one account of an agent: name, folder, signed in or not.
- **Usage**: limits of a profile: name, percentage left, reset time, time read.
- **Check result**: per agent: state, failed step, how to fix it, cleaned log.
- **Progress event**: stage, item, step, done, total.

## Non-Functional Requirements

- **NFR-001 (Security)**: NFR-001 of feature 009 stays: during a run the agent has no shell, file, web or server access.
- **NFR-002 (Privacy)**: ragpack never reads, copies or shows credentials and never changes an agent's settings.
- **NFR-003 (Accessibility)**: Everything works with the keyboard at 200% zoom. Text contrast is at least 4.5:1, control edges 3:1. State is never shown by color alone. Screen readers hear progress at 25, 50, 75 and 100% and errors, not every log line. Motion stops with `prefers-reduced-motion`.
- **NFR-004 (Layout)**: The existing design system is kept. At 960x640 the start button is always visible, with the reason beside it when it cannot be used. Loading usage does not move the layout.
- **NFR-005 (Performance)**: The start check delays the app by at most 5 seconds. At most about 5 progress events per second and stage.
- **NFR-006**: No new run-time dependency.

## Non-Goals

- Gemini CLI, OpenCode and other agents.
- Installing an agent, signing in to it, or changing its account.
- Prices, a remaining-time estimate, a log filter, or a history of runs.
- Writing modules first and building the overview from them, and updating only changed parts (review items 10 and 12): a quality trial after this feature.

## Success Criteria *(mandatory)*

- **SC-001**: A user changes agent, profile, model and effort for one run on one screen, without a visit to the AI Agents tab.
- **SC-002**: A signed-out default agent is visible within 5 seconds after the app starts.
- **SC-003**: With the default selection, writing the documents of ragpack itself sends fewer input tokens than writing all of them; the plan records both estimates.

## Acceptance Criteria

- [x] AC-1: Choice before every run, filled from the defaults; a change does not alter them; Write documents asks first (FR-001, FR-002).
- [x] AC-2: A real run with a non-default profile, model and effort uses all three; both profiles' settings files are unchanged (FR-003, FR-007).
- [x] AC-3: Old settings files load and give the former behaviour (FR-006).
- [ ] AC-4: Usage for two profiles matches the agent's own view and costs no model request; missing values say "Unknown"; a failure does not block a start (FR-009 to FR-011).
- [x] AC-5: Only selected documents are written; Rewrite keeps the old text on failure; a correction does not resend the code; the tokens used are shown (FR-012 to FR-015).
- [x] AC-6: The percentage never falls and reaches 100% only on success, also with failed documents, an empty repository and a cancel (FR-016).
- [x] AC-7: Tests show that log and check output hold no prompt, code, secret, e-mail address or home folder (FR-017, FR-018, FR-022).
- [ ] AC-8: The start check behaves as in User Story 5 for: no default, not installed, signed out, hanging, old version, no network, deleted profile (FR-019 to FR-021).
- [x] AC-9: The command line offers the same choices (FR-008).
- [x] AC-10: Real app checked in both themes at 960x640 and 1440x900, at 200% zoom and with the keyboard only (NFR-003, NFR-004).
- [ ] AC-11: The gate report for Antigravity and Codex was given to the user; only agents that passed are offered (FR-023).
- [x] AC-12: The full test suite passes offline.

## Assumptions and Risks

- The user installs Codex. When it is missing during stage B, Codex waits and the rest ships.
- Antigravity has no documented way to choose an account per run, so it shows "Current account".
- Structured usage needs a newer Claude Code than the version found on this computer (2.1.153). If the older text output cannot be read reliably, the app asks for an update (FR-010).
- Before ragpack is given to other people, the vendors' terms for programs that use a personal plan must be confirmed. This applies to feature 009 as well.
