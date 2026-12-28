# Tasks: Choose the AI agent, its account, model and effort

**Plan**: [plan.md](plan.md)

## Stage A

- [x] T1 Split `writing.ts` into run, picker and write form, without a change in behaviour
- [x] T2 (P1) Defaults per agent, profiles, choice (FR-002, FR-003, FR-006, FR-007)
- [x] T3 (P1) Session with correction and tokens (FR-014, FR-015)
- [x] T4 (P1) Models and usage without a model request (FR-005, FR-009 to FR-011)
- [x] T5 (P1) Check at the start with a cleaned log (FR-019, FR-022)
- [x] T6 (P2) Percentage and progress events (FR-016 to FR-018)
- [x] T7 (P2) Document selection, estimate, rewrite, tokens in the manifest (FR-012 to FR-015)
- [x] T8 (P2) Commands (FR-008)
- [x] T9 (U1) Percentage, process log, sidebar (FR-016 to FR-018)
- [x] T10 (U1) Start screen, banner, warning icon (FR-019 to FR-021)
- [x] T11 (U2) Choice with usage, estimate and documents before every run; Rewrite (FR-001, FR-004, FR-005, FR-009 to FR-013, FR-024)
- [x] T12 (U2) AI Agents tab: defaults, check log, optional chat connection (FR-002, FR-021, FR-022)
- [x] T13 Review of the combined change; docs and `ui-design.md`
- [x] T14 Full tests, ruff, frontend and sidecar build, real app (AC-10, AC-12)
- [x] T15 Real run with another profile, model and effort, after the user agreed (AC-2)

## Stage B

- [ ] T16 Trial of Antigravity and Codex, after the user agreed; report (AC-11). Antigravity: tried, not passed ([research.md](research.md)). Codex: open, the CLI is not installed

## Stage C

- [ ] T17 Add the agents that passed

## Results of stage A (T14, 2026-12-28)

- Tests: 874 passed with `-n 8` (205 s); ruff clean; lock file unchanged.
- Real app (release build with the built sidecar), its own data folder and home, and a fake agent program that asks for no model: start with no default, save defaults, another profile with its usage, a scan with one failing document and one corrected citation, Rewrite, Cancel, a signed-out default, a hanging agent.
- The percentage went from 0% to 100% without a step back, and the defaults did not change after a run with other choices.
- Hanging agent: the app opened 6.3 s after the program started, 5 s of them the limit of the start screen; the banner followed when the check gave up, after 23 s.
- Keyboard only: from the sidebar through every field to Start scan, with a visible focus ring; nothing focused was behind the bottom bar.
- 960x640 and 1440x900 in both themes, and 200% zoom: no horizontal scrolling. Edges of fields and bordered buttons are at least 3:1.
- Not checked: a screen reader, macOS and Linux.

## Real run (T15, 2026-12-28)

- Claude Code 2.1.153 with a second profile, model `haiku`, effort medium, two documents of a small sample repository: both written and accepted at the first try in 14 s including the scan; 14,120 input and 1,394 output tokens, recorded per document in the manifest.
- `settings.json`, `settings.local.json` and `CLAUDE.md` of both profiles were unchanged, and no ragpack default was saved.
- `haiku` was Claude Haiku 4.5 there. The effort was passed on, but its effect was not measured.
- No citation had to be corrected, so the second message in a real session is still only tested with the fake agent; if the session is gone, the whole prompt is sent again.
