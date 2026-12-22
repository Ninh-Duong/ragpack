# Build ragpack-setup.exe: assets, sidecar, then the Tauri NSIS installer.
# Prerequisites: uv, Node.js 20+, Rust (rustup) with Visual Studio C++ Build Tools.
# Usage (from the repository root): pwsh scripts/build_installer.ps1 [-SkipAssets]
param([switch]$SkipAssets)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

uv sync --extra claude
if (-not $SkipAssets) { uv run python scripts/fetch_assets.py; if ($LASTEXITCODE) { throw "fetch_assets failed" } }
uv run pytest -q; if ($LASTEXITCODE) { throw "tests failed" }
uv run pyinstaller packaging/ragpack.spec --noconfirm --log-level WARN; if ($LASTEXITCODE) { throw "sidecar build failed" }

Push-Location app
try {
    npm install --no-audit --no-fund
    if (-not (Test-Path src-tauri/icons/icon.ico)) { npx tauri icon icon-source.svg }
    npm run tauri build; if ($LASTEXITCODE) { throw "tauri build failed" }
} finally { Pop-Location }

Get-ChildItem app/src-tauri/target/release/bundle/nsis/*.exe | ForEach-Object { "Installer: $($_.FullName)" }
