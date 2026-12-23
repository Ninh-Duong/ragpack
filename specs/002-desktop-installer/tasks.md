# Tasks: ragpack desktop app and installer

**Input**: [plan.md](plan.md), [spec.md](spec.md), [research.md](research.md), [ui-design.md](ui-design.md), [data-model.md](data-model.md), [contracts/sidecar-cli.md](contracts/sidecar-cli.md), [quickstart.md](quickstart.md)

**Prerequisite**: feature 001 Phases 1–3 complete (scan, pack, CLI).

**Tests**: pytest for every Python sidecar command (offline, temp files, keyring mocked). Shell and installer are verified with the quickstart scenarios.

## Format: `[ID] [P?] [Story] Description`

## Phase 1: Setup

- [X] T001 Add `keyring` to dependencies and `pyinstaller` to the dev group in `pyproject.toml`
- [X] T002 Scaffold the Tauri 2 project in `app/` (Vite vanilla TypeScript): `app/package.json` (deps `@tauri-apps/api`, `@tauri-apps/plugin-shell`, `@tauri-apps/plugin-dialog`, `marked`, `mermaid`; dev `vite`, `typescript`, `@tauri-apps/cli`), `app/index.html`, `app/vite.config.ts`, `app/tsconfig.json`, `app/src-tauri/Cargo.toml`, `app/src-tauri/build.rs`, `app/src-tauri/src/main.rs` (registers shell and dialog plugins only)
- [X] T003 Configure `app/src-tauri/tauri.conf.json`: product `ragpack`, NSIS bundle with `installMode: "currentUser"`, resources `dist/ragpack/` (one-folder sidecar) and `assets/`; `app/src-tauri/capabilities/default.json` allowing only the scoped command `$RESOURCE/ragpack/ragpack.exe` and the folder dialog

## Phase 2: Foundational

- [X] T004 Implement `app/src/sidecar.ts`: `run(args): Promise<any>` (runs the sidecar with `--json`, sets `RAGPACK_ASSETS` to the resource dir, parses stdout, throws `{error}` on non-zero exit) and `stream(args, onLine)` for progress lines with a `kill()` handle
- [X] T005 Implement `app/src/styles.css`: tokens for dark and light from ui-design.md (`--bg`, `--surface`, `--muted`, `--text`, `--text-muted`, `--border`, `--accent`, `--on-accent`, `--danger`, `--warning`, `--focus`), `prefers-color-scheme` + `[data-theme]` override, system font stacks, 4 px spacing scale, focus ring 2 px with offset, reduced-motion rule, components (sidebar, button, badge, card, table, tabs, field, alert)
- [X] T006 Implement `app/src/main.ts`: sidebar router (Repos, New scan, Agents, Settings; Pack viewer opened from Repos), `aria-current`, focus to `h1` after navigation, one `aria-live="polite"` status region, inline Lucide SVG icons with `aria-hidden`

## Phase 3: User Story 1 - Install once, ready to run (P1)

**Independent Test**: quickstart scenario 1.

- [X] T007 [US1] Create `packaging/ragpack.spec` (PyInstaller one-folder build of `src/ragpack/__main__.py`, collecting `tree_sitter_language_pack`, `fastembed`, `onnxruntime`, `mcp`) producing `dist/ragpack/` (one-folder; bundled as a Tauri resource, see research D3)
- [X] T008 [US1] Write `docs/installer.md` (build steps, per-user install, upgrade keeps data, uninstall keeps packs, signing note, Semgrep risk)

## Phase 4: User Story 2 - Scan from the app (P1)

**Independent Test**: quickstart scenario 3.

- [X] T009 [US2] Add `--progress` to `ragpack scan` in `src/ragpack/cli.py`: emit one JSON line per stage `{"stage","status","elapsed"}` before the summary (stages: list, security, redact, codemap, index, done; redact always runs)
- [X] T010 [US2] Implement `src/ragpack/registry.py`: `repos.json` add/update on scan (`path`, `name`, `pack`, `profile`, `last_scan`, `revision`), `list_repos()` with computed `status` "missing" | "changed" | "up-to-date", `remove(path, delete_pack=False)`; CLI `repos`, `repos remove` in `src/ragpack/cli.py`
- [X] T011 [US2] Implement `app/src/screens/scan.ts`: folder picker, profile radio cards from `ragpack profiles --json`, start/cancel, stage list with elapsed time, summary card, errors under the folder field with `role="alert"`
- [X] T012 [P] [US2] Tests in `tests/test_desktop_sidecar.py` (registry statuses, remove with and without pack) and progress lines in `tests/test_llm_cli.py`

## Phase 5: User Story 3 - Connect AI agents (P1)

**Independent Test**: quickstart scenario 2.

- [X] T013 [US3] Implement `src/ragpack/clients.py`: `CLIENTS` table (claude-code `~/.claude.json`, claude-desktop `%APPDATA%/Claude/claude_desktop_config.json`, codex `~/.codex/config.toml`, antigravity `~/.gemini/config/mcp_config.json`), `status(client)`, `connect(client, command)` (backup to `<file>.ragpack-backup`, JSON: set `mcpServers.ragpack`; TOML: remove then append `[mcp_servers.ragpack]` and validate with `tomllib`), `disconnect(client)`; parse failure → no change, error with path; CLI `clients`, `connect`, `disconnect` in `src/ragpack/cli.py`
- [X] T014 [US3] Implement `app/src/screens/agents.ts`: client cards with status, Connect/Disconnect, disabled reason for not found, restart note
- [X] T015 [P] [US3] Tests in `tests/test_desktop_sidecar.py` (clients; home dirs patched to `tmp_path`; other servers kept; backup written; invalid JSON/TOML unchanged; disconnect removes only ragpack)

## Phase 6: User Story 4 - Browse a pack (P2)

**Independent Test**: open a sample pack; every document, diagram, finding and score shown.

- [X] T016 [US4] Add CLI `show` and `open-citation` in `src/ragpack/cli.py` (show returns manifest, documents, tree, findings, eval report; open-citation opens the file with the OS default handler)
- [X] T017 [US4] Implement `app/src/screens/pack.ts`: tabs Documents / Folder tree / Findings / Evaluation; Markdown via `marked`, Mermaid render with source + error note on failure, inferred items styled with label, citation links calling `open-citation`, severity badges with icon + text

## Phase 7: User Story 5 - Manage repositories (P2)

**Independent Test**: quickstart scenario 4.

- [X] T018 [US5] Implement `app/src/screens/repos.ts`: table with status badges, Open / Rescan / Remove (confirmation dialog with "also delete pack" checkbox), Locate for missing, empty and loading states, refresh every 30 s while visible

## Phase 8: User Story 6 - Own model settings (P3)

**Independent Test**: quickstart scenario 5.

- [X] T019 [US6] Implement `src/ragpack/settings.py`: `settings.json` (`provider` "none"|"claude"|"ollama", `model`, `ollama_url`, `api_key_set`; `theme` removed by T027), API key via `keyring` service `ragpack` user `anthropic`; `llm.py` reads the key from keyring before the environment; CLI `settings`, `settings set`, `settings set-key` (stdin), `settings remove-key`
- [X] T020 [US6] Implement `app/src/screens/settings.ts`: provider radios, model field, password key field showing last 4 characters, Remove key, Ollama URL with inline error, theme select
- [X] T021 [P] [US6] Tests in `tests/test_desktop_sidecar.py` (settings; keyring mocked; key never written to `settings.json`)

## Phase 9: Polish

- [X] T022 [P] Write `docs/desktop-app.md` (screens, keyboard use, client config locations) and add the installer line to `README.md`
- [X] T023 Review the built UI against the ui-design.md accessibility checklist with `/ui-ux-pro-max`; fix findings
- [X] T024 Run `uv run pytest`; on a machine with Rust, run `npm run tauri build` and quickstart scenarios 1–6
  - 2026-12-23: `uv run pytest` 129 passed. `scripts/build_installer.ps1` (assets, tests, PyInstaller, `tauri build`, Rust 1.100, Node 24) produced `app/src-tauri/target/release/bundle/nsis/ragpack_0.1.0_x64-setup.exe` (325 MiB).
  - Verified from the terminal with the built sidecar `dist/ragpack/ragpack.exe`: `version` prints 0.1.0; `scan --profile quick --json --progress` of a temp git repository streams every stage and the summary (with `RAGPACK_ASSETS=assets`: no skipped checks, vector search on); `mcp` keeps running with an open, silent stdin for 3 seconds; against a fake home (`USERPROFILE`, `HOME`, `APPDATA` in a temp folder) `clients` lists all four clients, `connect codex` adds only `[mcp_servers.ragpack]` next to an existing server and writes `config.toml.ragpack-backup`, `disconnect codex` restores the other server only.
  - Not verified (manual GUI): scenario 1 (install on a clean offline VM, scan from the app), scenario 2 in the app and client restart, scenario 3 app-side scan, scenario 4 Repositories screen, scenario 5 key saved from the app, scenario 5b in the app, scenario 6 keyboard only.

## Phase 10: Close gaps (Session 2026-12-23, see spec Clarifications)

- [X] T025 [US6] Tests first in `tests/test_llm_cli.py`: a scan with an own model configured writes the documents (`write docs` stage after `done`, `documents` in the summary, configured model and Ollama URL used); model errors are reported per document and the scan exits 0; `--no-generate` calls no model
- [X] T026 [US6] Implement in `src/ragpack/cli.py`: after `scan`, when `settings.provider` is not `none` and `--no-generate` is absent, call `llm.generate` with the saved provider, model and `ollama_url`, then `index.build`; `llm.generate` reports unreachable models (`OSError`) per document like refusals
- [X] T027 `ragpack generate` and `ragpack eval` default to the saved provider, model (same provider only) and `ollama_url`; flags `--provider`, `--model`, `--ollama-url` override; test in `tests/test_llm_cli.py`
- [X] T028 Remove the unused `theme` key from `src/ragpack/settings.py` (older files: ignored), `data-model.md` and `app/src/screens/settings.ts`; test in `tests/test_desktop_sidecar.py`
- [X] T029 [US6] `app/src/screens/scan.ts`: label the `write docs` stage and show the written and failed documents in the summary card
- [X] T030 Fix test file names in this file (T012, T015, T021 point to the real test files)
- [X] T031 Update `contracts/sidecar-cli.md`, `docs/desktop-app.md` and `docs/installer.md`

## Dependencies

Setup → Foundational → US1–US3 (P1, any order) → US4, US5 → US6 → Polish. Python tasks (T009, T010, T013, T016, T019) do not need Rust and can run first.

## Implementation strategy

Build all Python sidecar commands with tests first (they are usable from the terminal), then the UI screens, then package and verify on a build machine.
