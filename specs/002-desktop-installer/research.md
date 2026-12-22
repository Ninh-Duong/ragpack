# Research: desktop app and installer

Date: 2026-12-18.

## D1. Where the logic lives

- **Decision**: All logic (scan, client connection, repository registry, model settings, change detection) is in the Python core as CLI commands with `--json` output. The Tauri shell only renders the UI and runs the sidecar.
- **Rationale**: One language for logic, testable with pytest; the shell stays a thin view. Same commands work from a terminal (FR-012, SC-004).
- **Alternatives**: Rust commands in the Tauri shell (second implementation of the same logic).

## D2. Shell and UI

- **Decision**: Tauri 2 with the shell plugin's sidecar support; UI in plain TypeScript, HTML and CSS built with Vite. Libraries: `marked` (Markdown), `mermaid` (diagrams), inline Lucide SVG icons. No UI framework.
- **Rationale**: Five screens with simple state do not need React; fewer dependencies (constitution V).
- **Alternatives**: React + shadcn (heavier), Electron (larger install, more memory).

## D3. Installer

- **Decision**: Tauri's NSIS bundler produces `ragpack-setup.exe` with `installMode: "currentUser"` (no admin rights, FR-002). Resources bundled: the PyInstaller **one-folder** build of `ragpack` (`resources/ragpack/ragpack.exe` + `_internal/`) and `assets/` (gitleaks, osv-scanner + offline database, Semgrep + rules, embedding model, tree-sitter parsers). The UI runs it through the shell plugin as a scoped command `$RESOURCE/ragpack/ragpack.exe` and passes `RAGPACK_ASSETS=<resource dir>/assets`.
- **Why one-folder, not `externalBin`**: `externalBin` takes a single executable, which would force a PyInstaller one-file build that unpacks itself on every call (seconds per call); the app calls the sidecar every 30 seconds.
- **Rationale**: One build command, upgrade-in-place keeps the user data directory (FR-004); uninstall removes only program files (FR-003).
- **Risk**: Semgrep on Windows and its packaging into the bundle; if it fails, the build ships without it and scans record `semgrep` as skipped. Code signing is optional (unsigned builds trigger SmartScreen warnings).

## D4. Client configuration files

| Client | File | Format | Entry |
|---|---|---|---|
| Claude Code | `~/.claude.json` | JSON | `mcpServers.ragpack` |
| Claude Desktop | `%APPDATA%\Claude\claude_desktop_config.json` | JSON | `mcpServers.ragpack` |
| Codex | `~/.codex/config.toml` | TOML | `[mcp_servers.ragpack]` table |
| Antigravity | `~/.gemini/config/mcp_config.json` | JSON | `mcpServers.ragpack` |

Entry value: `{"command": "<sidecar path>", "args": ["mcp"]}`. Before writing, the file is copied to `<file>.ragpack-backup`. JSON files are parsed and rewritten keeping other keys; the TOML file is edited as text: the `[mcp_servers.ragpack]` table is removed and appended (standard-library `tomllib` validates the result). A file that does not parse is left unchanged and the error is returned (US3 scenario 4). Paths must be re-checked against each client's documentation at implementation time; they live in one table in code.

## D5. Secrets

- **Decision**: The Claude API key is stored with `keyring` (Windows Credential Manager). The settings file stores only `provider`, `model` and an `api_key_set` flag.
- **Rationale**: FR-011, SC-006. One dependency for a cross-platform credential store.

## D6. Repository registry and change detection

- **Decision**: `<data dir>/repos.json` lists repository entries. `ragpack repos --json` returns each with a status computed from `git rev-parse HEAD` and `git status --porcelain` against the pack's manifest; the app calls it every 30 seconds while visible.
- **Rationale**: Meets SC-005 (under 1 minute) without file watchers.

## D7. Visual design (from `/ui-ux-pro-max`, adjusted)

- **Style**: dark-first developer tool with a matching light theme (spec FR-014 requires both). Theme follows the system setting, with a manual override.
- **Fonts**: system fonts so nothing is downloaded: `"Segoe UI Variable", "Segoe UI", system-ui` for text, `"Cascadia Mono", Consolas, monospace` for code and paths. (The suggested IBM Plex Sans / JetBrains Mono need network or bundling and add nothing essential.)
- **Palette**: tokens in [ui-design.md](ui-design.md); accent green `#22C55E` for the primary action, slate surfaces.
- **Rejected suggestion**: the "FAQ/Documentation landing" page pattern does not fit a desktop tool; a sidebar app layout is used instead.
