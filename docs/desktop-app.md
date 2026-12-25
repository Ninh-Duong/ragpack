# Desktop app

The ragpack app (Windows first) is a thin Tauri window over the same `ragpack` command line tool; every action runs a sidecar command with `--json` ([contract](../specs/002-desktop-installer/contracts/sidecar-cli.md)). A scan from the app and from the terminal produce the same pack.

## Screens

| Screen | What you do |
|---|---|
| Repositories | See every scanned repository with status (Up to date, Changed, Missing), last scan and profile; Open, Rescan, Remove, Locate. Refreshes every 30 seconds. |
| New scan | Pick a folder, a profile (limits and time budget shown) and who writes the documents, then press Start scan once. Follow the scan stages and each document, cancel, read the result. |
| Pack | Tabs for Documents (Markdown with Mermaid diagrams; inferred statements marked; citations open the file), Folder tree, Findings, Evaluation. **Write documents (n)** writes what is unwritten or stale. |
| Agents | Connect or disconnect ragpack for Claude Code, Claude Desktop, Codex and Antigravity. |
| Settings | Optional own model (Claude API key or local Ollama) and theme (kept by the app itself, not in `settings.json`). |

## Connecting agents

Connecting lets an agent search and update packs while you work with it. It is not needed to get the documents written.

Connect edits only the `ragpack` entry of the client's configuration and keeps a `<file>.ragpack-backup` copy first. A file that cannot be parsed is left untouched and the error is shown. Restart the client afterwards.

| Client | Configuration file |
|---|---|
| Claude Code | `%USERPROFILE%\.claude.json` (`mcpServers.ragpack`) |
| Claude Desktop | `%APPDATA%\Claude\claude_desktop_config.json` (`mcpServers.ragpack`) |
| Codex | `%USERPROFILE%\.codex\config.toml` (`[mcp_servers.ragpack]`) |
| Antigravity | `%USERPROFILE%\.gemini\config\mcp_config.json` (`mcpServers.ragpack`) |

The same works from a terminal: `ragpack clients`, `ragpack connect codex`, `ragpack disconnect codex`.

## Who writes the documents

A scan finds files, symbols and findings by itself. Explanations need an AI, and you choose which one on New scan:

| Writer | Needs | Where redacted code goes |
|---|---|---|
| Claude Code | Claude Code installed and signed in | its provider; uses your plan |
| Own model | Claude API key or Ollama, set in Settings | the Claude API, or your Ollama server |
| Scan only | nothing | nowhere |

- No AI is used until you choose one. The app remembers the choice and shows it before each start.
- Claude Code does not need a connection on the Agents screen, and its configuration is not changed. It runs without any tools: ragpack sends the code and saves the answer.
- Up to three documents are written at a time. A large document can take a few minutes. The run goes on when you open another screen of the app; closing the app stops it.
- **Cancel** stops the writer and keeps finished documents. **Write documents** on the pack continues with the rest.
- When Claude Code is signed out or its usage limit is reached, the run stops and the remaining documents are listed as skipped. One failed document does not stop the others. A writer problem never fails the scan.

From a terminal:

```sh
ragpack writers                                   # who is ready, and what is missing
ragpack scan <repo> --writer claude-code
ragpack generate <repo or pack> --writer claude-code   # write what is unwritten or stale
ragpack scan <repo> --writer none                 # scan only
ragpack settings set writer claude-code           # default for later runs
```

With no writer saved, `ragpack scan` uses the own model when Settings names one. `ragpack eval` always uses the own model.

## Secrets

The Claude API key is stored in Windows Credential Manager (service `ragpack`). `settings.json` only records that a key is set; the app shows its last four characters.

## Keyboard and accessibility

Every action works with the keyboard: Tab moves in visual order, Enter or Space activates, Escape closes dialogs. Focus is always visible and moves to the screen title after navigation. Status messages are announced to screen readers; colors always come with text and an icon. The theme follows the system unless set in Settings; animations stop when the system asks for reduced motion.
