# UI design: ragpack desktop app

Reviewed with `/ui-ux-pro-max` (design-system query: developer tool, desktop, code scanner). Priorities: accessibility, interaction feedback, consistency.

## Layout

```text
┌────────────┬──────────────────────────────────────────────┐
│ ragpack    │  <Screen title>                 [primary CTA] │
│            │──────────────────────────────────────────────│
│ Repos      │                                              │
│ New scan   │  content (max width 1200px, 24px gutters)     │
│ Chat       │                                              │
│ AI Agents  │                                              │
│ Settings   │                                              │
│ v1.0  ◐    │  status region (aria-live="polite")          │
└────────────┴──────────────────────────────────────────────┘
```

- Left sidebar (220 px) with icon + text labels; the active item has an accent bar and `aria-current="page"`.
- One primary action per screen, top right; on New scan in a bar at the bottom that stays in view, with the choice in words and the reason when it cannot start.
- Minimum window 960×640; content scrolls, the sidebar does not.

## Screens

| Screen | Content | States |
|---|---|---|
| Start | list of ragpack core and the agents with their state as each check ends; "Open ragpack now"; hidden when the checks end within 0.4 s | opens after 5 s at the latest; core cannot run: error, reinstall note, Try again |
| Repositories | table: name, status badge (Up to date / Changed / Missing, icon + text), last scan, profile, actions (Open, Rescan; Remove quiet and set apart, with a dialog: keep or delete the data) | empty: "No repositories yet" + New scan button; loading: skeleton rows; missing: Locate / Remove |
| New scan | three groups: folder, scan profile cards, who writes (agent cards; account profile, model, effort; remaining usage at a fixed height; documents with estimates). Running: form becomes one line; large percentage, bar, elapsed time, phases Scan, Write, Index, work in progress, process log (fixed height, pauses scrolling when the user scrolls up), Cancel set apart. Ended: summary, tokens, Open pack, closed log | error: not a git repository, explained under the folder field; usage loading, unknown, Low under 20%, Limit reached, each in words with an icon; percentage never falls |
| Chat | repository; two closed groups "Who answers" (source cards, account, model, effort) and "Earlier chats" (open, delete); questions with answers; at the bottom a question box that stays in view, with the provider that gets the text, the switch for data about people, and Send or Cancel. "Who answers" is open before the first chat. An answer shows citations as buttons, "Not confirmed by the source", model, tokens, seconds, Right and Wrong | running: the steps in words and the elapsed time, box read-only; failed or cancelled: reason, question back in the box; "Not in this repository" with the searches; source not ready: card disabled with hint; question running in another chat: note and "Show it"; no repository: New scan |
| Pack viewer | tabs: Documents, Folder tree, Findings, People, Evaluation. People: filter, table of modules with people, share and last change; below a list of names in alphabetical order with the study form, handover and SKILL.md of the chosen person. Documents: left list, right rendered Markdown; `*(inferred)*` items shown with a dashed left border and "Inferred" label; citations are links that open the file in the default editor. Overview first, modules in their own group. Findings: one group per file with count and highest severity, filter by severity, option to hide test files. Header: folder, size, Copy path, Open folder, Save a copy | Mermaid error: source text + error note; pending docs: "Waiting for a model or agent" with instructions |
| AI Agents | Writing defaults: default agent, one card per agent with account profile, model, effort, model for module pages, status and Save. Connect to your AI chat, marked optional: one card per client: name, config path, status (Connected / Not connected / Not found), Connect or Disconnect button, "Restart the client to apply" note | failed check: log on the card with step, exit code, time, how to fix it, Copy log, Check again; default agent failed: banner and an icon with text in the sidebar; client not found: button disabled with reason; parse error: path + reason, nothing changed |
| Settings | Own model: provider radio (None / Claude API / Ollama), model field, API key field (password type, shows last 4 chars when set, Remove key button), Ollama URL; only the fields of the chosen provider; Review comments: GitHub and Bitbucket token, never shown; Storage card; theme: System / Light / Dark | Ollama not running: inline error with retry |

## Tokens

| Token | Dark | Light |
|---|---|---|
| `--bg` | `#0F172A` | `#F8FAFC` |
| `--surface` | `#1B2336` | `#FFFFFF` |
| `--muted` | `#272F42` | `#F1F5F9` |
| `--text` | `#F8FAFC` | `#0F172A` |
| `--text-muted` | `#94A3B8` | `#475569` |
| `--border` (separators, cards) | `#475569` | `#CBD5E1` |
| `--control` (edges of buttons and fields) | `#7C8AA0` | `#64748B` |
| `--accent` | `#22C55E` | `#15803D` |
| `--on-accent` | `#0F172A` | `#FFFFFF` |
| `--danger` | `#F87171` | `#B91C1C` |
| `--warning` | `#F59E0B` | `#B45309` |
| `--focus` | `#FFFFFF` | `#0F172A` |

Severity badges always pair color with text (Critical, High, Medium, Low, Info) and an icon.

Type scale 12 / 14 / 16 / 20 / 24, body 14 px with line-height 1.5 (desktop density), headings 600 weight. Spacing on a 4 px grid (4, 8, 12, 16, 24, 32). Radius 6 px. Motion 150 ms ease-out for state changes; none under `prefers-reduced-motion`.

## Accessibility checklist

- All controls reachable by Tab in visual order; Enter/Space activate; Escape cancels dialogs and a running scan prompt.
- Focus ring 2 px `--focus` with 2 px offset; never removed.
- Text contrast ≥ 4.5:1 and control edges ≥ 3:1 in both themes (measured on every screen for feature 012).
- Icon-only buttons have `aria-label`; decorative icons `aria-hidden="true"`.
- Progress and results announced through one `aria-live="polite"` region: 25, 50 and 75%, failures and the end, not every log line; errors use `role="alert"` next to their field.
- Chat: a new answer is announced as text, an error is an alert, steps are not announced; the focus stays in the question box. Below 480 px of height the question box scrolls with the page.
- Confirmation dialog before removing a repository or deleting a pack; destructive buttons use `--danger` and are placed apart from primary actions.
- After navigation, focus moves to the screen's `h1`.
