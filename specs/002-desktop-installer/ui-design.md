# UI design: ragpack desktop app

Reviewed with `/ui-ux-pro-max` (design-system query: developer tool, desktop, code scanner). Priorities: accessibility, interaction feedback, consistency.

## Layout

```text
┌────────────┬──────────────────────────────────────────────┐
│ ragpack    │  <Screen title>                 [primary CTA] │
│            │──────────────────────────────────────────────│
│ Repos      │                                              │
│ New scan   │  content (max width 1200px, 24px gutters)     │
│ Agents     │                                              │
│ Settings   │                                              │
│            │                                              │
│ v1.0  ◐    │  status region (aria-live="polite")          │
└────────────┴──────────────────────────────────────────────┘
```

- Left sidebar (220 px) with icon + text labels; the active item has an accent bar and `aria-current="page"`.
- One primary action per screen, top right.
- Minimum window 960×640; content scrolls, the sidebar does not.

## Screens

| Screen | Content | States |
|---|---|---|
| Repositories | table: name, status badge (Up to date / Changed / Missing, icon + text), last scan, profile, actions (Open, Rescan; Remove quiet and set apart, with a dialog: keep or delete the data) | empty: "No repositories yet" + New scan button; loading: skeleton rows; missing: Locate / Remove |
| New scan | step 1 folder picker (path shown in mono font); step 2 profile cards (radio group) with limits and budget; step 3 progress list by stage (list → redact → security → code map → index) with elapsed time; Cancel; summary card | error: not a git repository, explained under the folder field |
| Pack viewer | tabs: Documents, Folder tree, Findings, Evaluation. Documents: left list, right rendered Markdown; `*(inferred)*` items shown with a dashed left border and "Inferred" label; citations are links that open the file in the default editor. Overview first, modules in their own group. Findings: one group per file with count and highest severity, filter by severity, option to hide test files. Header: folder, size, Copy path, Open folder, Save a copy | Mermaid error: source text + error note; pending docs: "Waiting for a model or agent" with instructions |
| Agents | marked optional; one card per client: name, config path, status (Connected / Not connected / Not found), Connect or Disconnect button, "Restart the client to apply" note | not found: button disabled with reason; parse error: path + reason, nothing changed |
| Settings | Own model: provider radio (None / Claude API / Ollama), model field, API key field (password type, shows last 4 chars when set, Remove key button), Ollama URL; only the fields of the chosen provider; Storage card; theme: System / Light / Dark | Ollama not running: inline error with retry |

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
- Progress and results announced through one `aria-live="polite"` region; errors use `role="alert"` next to their field.
- Confirmation dialog before removing a repository or deleting a pack; destructive buttons use `--danger` and are placed apart from primary actions.
- After navigation, focus moves to the screen's `h1`.
