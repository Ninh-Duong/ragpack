# Desktop app

The ragpack app (Windows first) is a thin Tauri window over the same `ragpack` command line tool; every action runs a sidecar command with `--json` ([contract](../specs/002-desktop-installer/contracts/sidecar-cli.md)). A scan from the app and from the terminal produce the same pack.

## Screens

| Screen | What you do |
|---|---|
| Repositories | See every scanned repository with status (Up to date, Changed, Missing), last scan and profile; Open, Rescan, Remove, Locate. Refreshes every 30 seconds. |
| New scan | Pick a folder, choose a profile (limits and time budget shown), follow progress by stage, cancel, read the summary. With an own model set in Settings, a "Write documents with your model" stage follows and the summary lists each written or failed document. |
| Pack | Tabs for Documents (Markdown with Mermaid diagrams; inferred statements marked; citations open the file), Folder tree, Findings, Evaluation. |
| Agents | Connect or disconnect ragpack for Claude Code, Claude Desktop, Codex and Antigravity. |
| Settings | Optional own model (Claude API key or local Ollama) and theme (kept by the app itself, not in `settings.json`). |

## Connecting agents

Connect edits only the `ragpack` entry of the client's configuration and keeps a `<file>.ragpack-backup` copy first. A file that cannot be parsed is left untouched and the error is shown. Restart the client afterwards.

| Client | Configuration file |
|---|---|
| Claude Code | `%USERPROFILE%\.claude.json` (`mcpServers.ragpack`) |
| Claude Desktop | `%APPDATA%\Claude\claude_desktop_config.json` (`mcpServers.ragpack`) |
| Codex | `%USERPROFILE%\.codex\config.toml` (`[mcp_servers.ragpack]`) |
| Antigravity | `%USERPROFILE%\.gemini\config\mcp_config.json` (`mcpServers.ragpack`) |

The same works from a terminal: `ragpack clients`, `ragpack connect codex`, `ragpack disconnect codex`.

## Own model

By default the connected agent writes the pack's documents. When Settings names a provider (Claude or Ollama), every scan also writes the pending documents with that model, then rebuilds the search index. A model error (Ollama not running, a refusal, an API error) is shown per document; the scan itself still succeeds and the deterministic parts are kept. From a terminal: `ragpack settings set provider ollama`, `ragpack scan <repo>`; `ragpack scan --no-generate` skips the model. `ragpack generate` and `ragpack eval` use the same saved provider, model and Ollama URL unless `--provider`, `--model` or `--ollama-url` is given.

## Secrets

The Claude API key is stored in Windows Credential Manager (service `ragpack`). `settings.json` only records that a key is set; the app shows its last four characters.

## Keyboard and accessibility

Every action works with the keyboard: Tab moves in visual order, Enter or Space activates, Escape closes dialogs. Focus is always visible and moves to the screen title after navigation. Status messages are announced to screen readers; colors always come with text and an icon. The theme follows the system unless set in Settings; animations stop when the system asks for reduced motion.
