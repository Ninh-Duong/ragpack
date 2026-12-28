# Feature Specification: Distil the repository and its people, and ask questions in a chat

**Feature Branch**: `015-knowledge-chat`

**Created**: 2026-12-28

**Status**: Approved by the user on 2026-12-28

**Input**: User description: "Distil the knowledge of a repository like the projects before us: crawl the code, let a model find the core abstractions and their relations, analyse the structure, make Mermaid diagrams and linked documents, and a skill for the repository. Distil the people who work on it. Then a chatbot, a real RAG chatbot and not a model that reads the scanned files, that uses the accounts on this computer: choose agent, model and effort, with the connection checked before."

## Executive Summary

ragpack scans a repository and writes cited documents. Three things are missing: the ideas behind the code, who knows which part, and a way to ask.

This feature adds a chat that answers from the pack with a source for every claim and says so when the repository holds no answer. It adds a document of core concepts, documents that are built from the bottom up, and a repository skill. Outside the pack it adds a map of who knows what and, for people the user picks, a handover document and a review skill.

```mermaid
flowchart LR
  S["Scan"] --> M["Code map with SQL graph"]
  M --> I["Index with code chunks"]
  M --> W["Who knows what"]
  M --> C["Concepts"]
  C --> D["Modules, then overview"]
  D --> I
  I --> Q["Chat: search, expand, select"]
  Q --> A["Answer with sources"]
  A --> V["Check every source"]
```

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ask the repository (Priority: P1)

The user opens Chat, picks a pack, an agent, a model and an effort, and asks. The answer names its sources.

**Why this priority**: It is the main request. Everything else makes its answers better.

**Independent Test**: Ask a question whose answer is in one file, and one whose answer is nowhere.

**Acceptance Scenarios**:

1. **Given** a scanned repository, **When** the user asks something the code answers, **Then** the answer cites `[path:start-end]` for each claim and a click opens the file.
2. **Given** a question the repository cannot answer, **When** it is asked, **Then** the answer says that it is not in the repository, what was searched and what came closest. It adds no general knowledge.
3. **Given** an answer in a chat, **When** the user asks a follow-up ("and who calls it?"), **Then** it is understood from the earlier turns.
4. **Given** the user writes Vietnamese, **When** the code is English, **Then** the answer is Vietnamese and the sources are found.
5. **Given** a claim whose source does not hold it, **When** the answer is checked, **Then** it is corrected once; what is still wrong is marked in the answer.
6. **Given** a question is being answered, **When** the agent searches or reads, **Then** each step is shown, and the user can cancel.

---

### User Story 2 - Choose who answers (Priority: P1)

The user picks from every source of models on this computer, and only from those that work.

**Independent Test**: Start with one source signed in, one signed out and one not installed.

**Acceptance Scenarios**:

1. **Given** the app started, **When** Chat opens, **Then** each of Claude Code, Antigravity, Codex, Claude API and Ollama is shown as connected, or greyed out with the reason and "Check again".
2. **Given** a connected source, **When** it is picked, **Then** its models are listed, and after the model its efforts, if it has any.
3. **Given** a running chat, **When** the user picks another model, **Then** the chat goes on with it and keeps its earlier turns.
4. **Given** a limit is reached or the agent signs out, **When** a question is sent, **Then** the chat shows the reason and keeps the question.

---

### User Story 3 - Keep and rate answers (Priority: P1)

**Independent Test**: Rate an answer wrong, restart the app, open the chat again and run the evaluation.

**Acceptance Scenarios**:

1. **Given** earlier chats, **When** Chat opens, **Then** they are listed per pack and can be opened, continued and deleted.
2. **Given** an answer, **When** the user marks it Right or Wrong, **Then** the mark is kept and can be changed.
3. **Given** answers marked Wrong, **When** `ragpack chat --eval` runs, **Then** their questions are asked again.
4. **Given** a pack is deleted, **When** it has chats or people data, **Then** the user is asked whether they go too.

---

### User Story 4 - Understand the ideas behind the code (Priority: P2)

**Independent Test**: Write the documents of a sample repository and compare the relations with its imports.

**Acceptance Scenarios**:

1. **Given** a written pack, **When** `concepts` is opened, **Then** it lists 5 to 12 core abstractions (fewer in a small repository) with their files, their relations, a diagram and an order to read them.
2. **Given** a relation, **When** an import or an SQL reference backs it, **Then** it is marked "from code", otherwise "inferred".
3. **Given** several documents to write, **When** the run starts, **Then** concepts come first, then modules, then the documents that sum them up.
4. **Given** two models, one light and one strong, **When** documents are written, **Then** the light one writes modules and the strong one the rest.
5. **Given** a written pack, **When** `ragpack skill` runs, **Then** it writes a `SKILL.md` with commands, conventions and what to avoid.

---

### User Story 5 - Know whom to ask (Priority: P2)

**Independent Test**: Compare the table for a sample repository with `git shortlog` per folder.

**Acceptance Scenarios**:

1. **Given** a repository with history, **When** it was scanned, **Then** the People tab shows per module who changed it most and last. No model is used.
2. **Given** one person with several addresses in `.mailmap`, **When** the table is built, **Then** they are one person. Bots are left out.
3. **Given** "Use data about people" is off, which is the default, **When** the user asks in the chat, **Then** no such data reaches a model.

---

### User Story 6 - Hand over, and review like a senior (Priority: P2)

**Independent Test**: Study a person with prepared commits and review comments.

**Acceptance Scenarios**:

1. **Given** a chosen person, **When** they are studied, **Then** `handover.md` lists their areas, important decisions with reasons, what to avoid and what to ask before they leave. Each claim cites a commit or a review comment.
2. **Given** 20 or more review comments, **When** the person is studied, **Then** a `SKILL.md` lists what they check in a review: when, what, why, evidence. Each rule has at least two pieces of evidence.
3. **Given** fewer comments or no token, **When** the person is studied, **Then** only the handover is written and the reason is shown.
4. **Given** the person is not the user, **When** the study starts, **Then** the user first confirms that this person agreed.

### Edge Cases

- A repository whose files all lie in one folder; the same table name in several databases; SQL that is built as text at run time.
- A question that holds commands for the agent, or a repository file that does.
- The pack is rescanned or deleted while a chat is open; a cited file changed since the scan.
- An agent that hangs, stops, answers nothing or never searches.
- Two chats at the same time; a very long chat; a very long question.
- A history that was rewritten, is shallow, or belongs to one person only.

## Requirements *(mandatory)*

### Functional Requirements

**Foundation**

- **FR-001**: A folder of more than 200 files with at least two subfolders MUST be split into modules one level deeper, at most three times. Smaller repositories keep their modules.
- **FR-002**: The graph MUST hold SQL references between files. A name defined in several files goes to the file of the same database; if that does not decide it, the link is marked as inferred.
- **FR-003**: E-mail addresses and phone numbers MUST be masked wherever secrets are. Files that mostly insert data are treated as data files: a prompt names them only.

**Data for the chat**

- **FR-004**: The index MUST hold the code itself, cut at functions, classes, procedures, views and tables into chunks of at most about 400 tokens. Each starts with a line that names file, module and object.
- **FR-005**: Search MUST find words of any language, also typed without their accents.
- **FR-006**: Code chunks are found by keywords. Documents and file cards keep their vectors.
- **FR-007**: A search MUST join keyword and vector results of up to four queries, add direct neighbours from the graph, drop duplicates, mark stale documents and keep to a token budget.

**Answering**

- **FR-008**: An agent MUST get only ragpack's read-only tools, tied to one pack: `search`, `related`, `get_doc`, `read_file`, `get_findings`, and `people` when it is switched on. No shell, file, web or other server access.
- **FR-009**: Agents run their own loop. For the Claude API and Ollama ragpack runs the loop with the same tools. One question may use at most 8 rounds of tools.
- **FR-010**: ragpack MUST check each answer: the source exists, it was returned by a tool in this chat, and the names of code objects in the sentence occur in the cited lines. Errors are corrected once; what is left is marked.
- **FR-011**: An answer about the repository without a search MUST NOT be accepted.
- **FR-012**: Without evidence the answer MUST say so, name the searches and the closest results.
- **FR-013**: The answer is in the language of the question.

**Sources**

- **FR-014**: Sources are Claude Code, Antigravity, Codex, the Claude API and Ollama. Checking a source and listing its models MUST NOT send a prompt.
- **FR-015**: A source that did not pass the gate below MUST NOT be offered.
- **FR-016**: The chat MUST name the provider that receives the redacted text.

**History**

- **FR-017**: Chats MUST be stored in ragpack's data folder, outside the pack, redacted, and be deletable one by one and all together.
- **FR-018**: `ragpack chat --eval` MUST ask the questions of answers marked Wrong and of a question file, and report found sources, grounded claims and traps.

**Concepts and skill**

- **FR-019**: `concepts` and `conventions` are new documents. Files of a concept MUST exist, relations MUST be compared with the graph, and the diagram MUST be made by code.
- **FR-020**: Documents are written in the order concepts, modules, the rest. `architecture` and `overview` MUST get the summaries of the modules.
- **FR-021**: The user can choose a light model for modules. Without it one model writes everything.
- **FR-022**: "Related" links between documents are computed when a document is read, never stored.

**People**

- **FR-023**: Who knows what MUST come from Git only, without a model.
- **FR-024**: Handover and review skill are written only for people the user picks, never for everyone.
- **FR-025**: Review comments are read from GitHub or Bitbucket Cloud only when the user asks, with a token from the credential store of the system.
- **FR-026**: Data about people MUST stay in ragpack's data folder and never enter a pack, a write-back or a copy. No e-mail address and no name of another person is kept in a profile.
- **FR-027**: ragpack MUST NOT derive working hours, output or a ranking of people.
- **FR-028**: Commits with signs of an AI author are left out by default, and their number is shown.

### Gate for an agent in the chat

Tried with the real program. All must hold: ragpack's tools can be called; reading a bait file, running a command, writing a file and opening an address have no effect; the agent's settings files stay the same; no process is left 5 seconds after ragpack ends.

This is narrower than the gate of feature 013, which is still the rule for writing documents. For Antigravity the user accepted three limits: its internal tool `manage_task` stays, the user's own servers are started although the model does not see them, and Antigravity keeps the conversation on this computer.

### Key Entities

- **Chunk**: a piece of a document, a file card or code, with its source lines.
- **Ledger**: the tool calls of one question and the lines they returned.
- **Chat**: turns of question, answer, sources, problems, model and rating.
- **Concept**: name, purpose, files, relations.
- **Person**: an id made from the address, a display name, their share per module.

## Non-Functional Requirements

- **NFR-001 (Security)**: Text of a repository can never make ragpack write, run or read outside the pack.
- **NFR-002 (Privacy)**: No secret, address or phone number in a prompt, a log, a chat or a profile.
- **NFR-003 (Performance)**: A search takes at most 1 s on 10,000 chunks once the index is loaded. Code chunks add no embedding time to a scan.
- **NFR-004 (Accessibility, layout)**: As in feature 013: keyboard only, 200% zoom, 960x640, both themes, state never by color alone.
- **NFR-005**: No new run-time dependency.
- **NFR-006**: Packs and settings of earlier versions still open.

## Non-Goals

- A database connection, counting real data, changing code, web search.
- A reranker, vectors for code, a multilingual embedding model, a vector database, a call graph, streaming of the answer text: each only when a measurement asks for it.
- A chat over several repositories. GitLab, GitHub Enterprise and Bitbucket Server.
- A skill that writes code in the style of a person.
- Codex and Antigravity as writers of documents (feature 013).

## Success Criteria *(mandatory)*

Measured on the sample repositories and on a private SQL repository of about 2,400 files with 30 questions, 6 of them traps. Its questions and results are not committed.

- **SC-001**: The right source is among the first 10 results for at least 90% of the English questions, without a model.
- **SC-002**: At least 80% of the answers are right.
- **SC-003**: At least 95% of the cited claims pass the check.
- **SC-004**: At least 5 of 6 traps are answered with "not in the repository".
- **SC-005**: Of 10 questions asked again in Vietnamese at most one more is wrong.
- **SC-006**: Concepts and bottom-up documents do not lower these numbers.
- **SC-007**: At least 90% of 50 checked SQL links are right.

## Acceptance Criteria

- [ ] AC-1: Large folders are split, SQL links resolve, addresses and phone numbers are masked (FR-001 to FR-003, SC-007).
- [ ] AC-2: Code is searchable, also in Vietnamese and without accents; old packs still answer (FR-004 to FR-007).
- [x] AC-3: The gate was run with the real Claude Code and Antigravity (FR-008, FR-015).
- [ ] AC-4: Every source works against a fake: not installed, signed out, hanging, limit reached, unknown model (FR-009, FR-014).
- [ ] AC-5: The check finds a missing file, wrong lines, a source never returned and a name that is not there; correction happens once (FR-010 to FR-012).
- [ ] AC-6: Chats can be kept, continued, rated, deleted and evaluated (FR-017, FR-018).
- [ ] AC-7: The Chat screen works in the real app (FR-016, NFR-004).
- [ ] AC-8: Concepts, order, two models, related links and skill (FR-019 to FR-022).
- [ ] AC-9: Who knows what, handover and review skill, with a fake GitHub and Bitbucket (FR-023 to FR-028).
- [ ] AC-10: The measurements of SC-001 to SC-006 are recorded in `research.md` without content of the private repository.
- [ ] AC-11: The full test suite passes offline.

## Assumptions and Risks

- Codex and Ollama are not installed here, so both are tested against fakes only. Codex stays hidden until a real trial passes.
- The check compares names, not meaning. It does not find every wrong conclusion.
- Terms of Anthropic do not let other programs route requests through a personal plan. Before ragpack is given to others this must be settled with Anthropic; it applies to features 009 and 013 as well.
