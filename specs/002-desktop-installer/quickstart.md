# Quickstart validation: desktop app and installer

See [contracts/sidecar-cli.md](contracts/sidecar-cli.md) and [ui-design.md](ui-design.md).

## Prerequisites (build machine)

- Everything from feature 001, plus Rust (stable, via rustup), Node.js ≥ 20, and the WebView2 runtime (preinstalled on Windows 11).

## Build

```sh
uv run python scripts/fetch_assets.py          # scanners, model, parsers into assets/
uv run pyinstaller packaging/ragpack.spec      # sidecar into dist/ragpack/ (bundled as a resource)
cd app && npm install && npm run tauri build   # NSIS setup.exe under app/src-tauri/target/release/bundle/nsis/
```

## Scenario 1: install offline (US1, SC-001)

Install `ragpack-setup.exe` per user on a clean Windows VM, disconnect the network, open ragpack, scan a sample repository with the quick profile. Expect no skipped checks for missing tools and no network attempts.

## Scenario 2: connect agents (US3, SC-002, SC-003)

With a client config holding two other servers, click Connect, then Disconnect. Expect only the `ragpack` entry added and removed, a `.ragpack-backup` file, and the client listing ragpack tools after restart.

## Scenario 3: same pack from app and CLI (SC-004)

Scan the same repository from the app and with `ragpack scan --profile standard`; compare file lists and manifest fields except timestamps.

## Scenario 4: change detection (US5, SC-005)

Commit a change in a scanned repository; within 1 minute the Repositories screen shows Changed.

## Scenario 5: no secrets on disk (SC-006)

Save an API key, then search the install and data folders for it: no match.

## Scenario 5b: own model writes documents (US6)

Set `ragpack settings set provider ollama`, then scan: the progress shows `write docs` and the summary lists each document. With Ollama stopped the scan still succeeds and every document reports the connection error. `ragpack settings set provider none` (or `scan --no-generate`) calls no model.

## Scenario 6: keyboard only (SC-007)

Complete scan, connect, browse and settings with the keyboard only; focus always visible.
