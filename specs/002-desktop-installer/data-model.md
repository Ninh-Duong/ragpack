# Data Model: desktop app and installer

Stored in the ragpack data directory (`%LOCALAPPDATA%\ragpack-data`), which upgrades and uninstalls keep.

## RepositoryEntry (`repos.json`, list)

| Field | Type | Rule |
|---|---|---|
| `path` | string | absolute folder path, unique key |
| `name` | string | folder name |
| `pack` | string | pack folder |
| `profile` | string | last profile used |
| `last_scan` | ISO 8601 | |
| `revision` | string | commit at last scan |

Computed on read (not stored): `status` = `missing` (folder gone) \| `changed` (HEAD differs or working tree dirty since scan) \| `up-to-date`.

Removing an entry deletes the pack only when the request says `delete_pack: true`.

## ClientConnection (computed)

`{client, config_path, status: "connected"|"not-connected"|"not-found", error?}` where `not-found` means the client's config folder does not exist.

## ModelSetting (`settings.json`)

`{"provider": "none"|"claude"|"ollama", "model": "...", "ollama_url": "http://localhost:11434", "api_key_set": bool}`. Unknown keys from older files (such as `theme`) are ignored; the app keeps its theme in `localStorage`. The API key itself lives only in the OS credential store under service `ragpack`, user `anthropic`.

## Installation

Version and install scope come from the installer; the app reads its version from the Tauri app config.
