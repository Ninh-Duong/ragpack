# Installer (Windows)

`ragpack-setup.exe` installs everything before the first run; nothing is downloaded afterwards.

## What it installs

- The desktop app (Tauri, uses the WebView2 runtime that ships with Windows 11).
- The `ragpack` sidecar: a PyInstaller one-folder build (`ragpack/ragpack.exe` + `_internal/`) that is also the CLI and the MCP server.
- `assets/`: gitleaks, osv-scanner and its offline vulnerability databases, Semgrep rules, the embedding model, tree-sitter parsers.

It installs per user (no administrator rights). Upgrading keeps settings (older `settings.json` files with a `theme` key still load; the key is ignored), the repository list and packs (they live in `%LOCALAPPDATA%\ragpack-data`, outside the install folder). Uninstalling removes program files only; scanned repositories and packs stay.

## Build

On a Windows machine with Python and `uv`, Node.js 20+, Rust (stable, via rustup) and the Visual Studio C++ Build Tools:

```powershell
pwsh scripts/build_installer.ps1          # assets, tests, sidecar, installer
pwsh scripts/build_installer.ps1 -SkipAssets
```

Output: `app/src-tauri/target/release/bundle/nsis/ragpack_<version>_x64-setup.exe`; the sidecar is also left in `dist/ragpack/ragpack.exe` for terminal checks (`dist/ragpack/ragpack.exe version`). The app icon is generated once from `app/icon-source.svg`.

## Versions

One version number is carried by the core (`pyproject.toml`, `src/ragpack/__init__.py`), the app (`app/package.json`, `app/src-tauri/Cargo.toml`) and the installer (`tauri.conf.json`). A person chooses each release version; set it everywhere at once:

```powershell
uv run python scripts/set_version.py           # print the current versions
uv run python scripts/set_version.py 0.2.0     # set the release version
```

`tests/test_version.py` fails if the five places disagree. The installer file name carries the version; installing a newer version upgrades in place and keeps settings, the repository list and packs; installing an older version over a newer one is refused (`allowDowngrades: false`). The app shows its version in the sidebar and warns if the bundled core reports a different one. `ragpack version` prints the core version.

## Notes and risks

- Semgrep: the Semgrep engine is not yet bundled; scans record `semgrep` as skipped until it is added to `assets/bin`.
- The sidecar runs through the shell plugin as the scoped command `$RESOURCE/ragpack/ragpack.exe` (see `app/src-tauri/capabilities/default.json`); verify the scope on the first build.
- Unsigned installers trigger a SmartScreen warning; sign the installer for distribution.
