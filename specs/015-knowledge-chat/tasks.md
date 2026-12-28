# Tasks: Distil the repository and its people, and ask questions in a chat

**Plan**: [plan.md](plan.md)

- [x] T1 Spec, plan, tasks, constitution 1.2.0
- [x] T2 Gate with the real Claude Code and Antigravity: both passed ([research.md](research.md), AC-3)
- [ ] T3 Foundation: modules, SQL graph, masking; 50 links checked (AC-1)
- [ ] T4 Code chunks, tokens of any language, `search`, `related`; search measured alone (AC-2, SC-001)
- [ ] T5 Toolbox, MCP `--chat`, sources, answer, check, history (AC-4, AC-5, AC-6)
- [ ] T6 Chat screen and commands (AC-7)
- [ ] T7 First measurement of the whole chat (AC-10)
- [ ] T8 Concepts, order, two models, related links, skill; second measurement (AC-8, SC-006)
- [ ] T9 People: map, handover, review skill, People tab (AC-9)
- [ ] T10 Docs, full tests, release build, real app, convergence (AC-11)

After each part: `ponytail-review`, `code-review`, tests, one local commit. No push and no merge.

## Decisions agreed in advance

The user asked for one run without questions in between.

| If | Then |
|---|---|
| Antigravity cannot call ragpack's tools | It is hidden, the work goes on |
| Codex or Ollama is not installed | Fakes only; Codex stays hidden, Ollama appears when it runs, with a note |
| A token, or data of another person, is needed | No real run; fakes only. A real study only of the user's own commits |
| Answers have to be graded | Provisional grading against answers written from the code, marked as provisional |
| More than 80% of the 5 hour limit is used | Real runs wait, work without a model goes on |
| A target is missed | One fix within the plan, then the real number is recorded. No reranker and no vectors for code |
| Tests or a build stay broken after two tries | That part is not committed and is noted here |
