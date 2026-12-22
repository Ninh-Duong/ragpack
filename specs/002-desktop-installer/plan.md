# Implementation Plan: ragpack desktop app and installer

**Branch**: `002-desktop-installer` | **Date**: 2026-12-18 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/002-desktop-installer/spec.md`

## Summary

A Tauri 2 shell with a plain TypeScript UI runs the ragpack Python core as a bundled sidecar. All product logic (repository registry, change detection, client connection, model settings) is added to the Python CLI with JSON output, so it is tested with pytest and shared with terminal users. An NSIS per-user installer bundles the sidecar and every run-time asset. Decisions: [research.md](research.md); screens and tokens: [ui-design.md](ui-design.md).

## Technical Context

**Language/Version**: Python ≥ 3.11 (core and sidecar logic); TypeScript 5 (UI); Rust stable (Tauri shell, generated code only)

**Primary Dependencies**: Tauri 2 + `tauri-plugin-shell` (sidecar) + `tauri-plugin-dialog` (folder picker); Vite; `marked`; `mermaid`; Python `keyring`; PyInstaller (build only)

**Storage**: JSON files in the ragpack data directory; API key in Windows Credential Manager

**Testing**: pytest for all sidecar commands (client config edits on temp files, registry, settings with a mocked keyring); manual quickstart scenarios for the shell and installer

**Target Platform**: Windows 10/11 x64; code kept portable (paths from one module, no Windows-only APIs in Python except through `keyring`)

**Project Type**: desktop app + installer around the feature 001 CLI

**Performance Goals**: app ready under 3 s; repository status refresh every 30 s

**Constraints**: no run-time downloads; secrets only in the credential store; WCAG AA contrast in light and dark

**Scale/Scope**: 5 screens; 4 AI clients; tens of repositories

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

| Principle (v1.1.0) | How the plan meets it | Status |
|---|---|---|
| I. Spec First | spec 002 written and validated | Pass |
| II. Local-First | everything bundled; no fonts or libraries fetched at run time; own model opt-in | Pass |
| III. No Secrets | API key in credential store; settings keep only a flag; SC-006 check | Pass |
| IV. Reproducible | app and CLI share the same core (SC-004) | Pass |
| V. Simplicity | no UI framework; logic in one language; one new Python dependency (`keyring`) | Pass |
| VI. Agent-First | unchanged pack format; app is a viewer | Pass |
| Docs gate | `docs/desktop-app.md`, `docs/installer.md`; README gets one install line | Pass |

Post-design re-check: Pass.

## Project Structure

### Documentation (this feature)

```text
specs/002-desktop-installer/
├── plan.md
├── research.md
├── ui-design.md
├── data-model.md
├── quickstart.md
├── contracts/sidecar-cli.md
└── tasks.md
```

### Source Code (repository root)

```text
src/ragpack/
├── clients.py            # client config table, connect/disconnect, backups
├── registry.py           # repos.json, status computation
└── settings.py           # settings.json + keyring
app/                      # Tauri project
├── index.html
├── src/
│   ├── main.ts           # router, sidecar calls, screens
│   ├── screens/*.ts      # repos, scan, pack, agents, settings
│   └── styles.css        # tokens and components
├── package.json
└── src-tauri/
    ├── tauri.conf.json   # NSIS currentUser, sidecar + resources
    ├── capabilities/default.json
    └── src/main.rs       # plugin setup only
packaging/
└── ragpack.spec          # PyInstaller one-folder build
```

**Structure Decision**: Python logic beside the core modules; a separate `app/` Tauri project that holds no product logic.

## Complexity Tracking

No violations.

## Notes

- The build machine needs Rust; it is not installed in the current development environment, so the shell and installer are built and verified on a machine with the toolchain (quickstart scenarios 1–6).
