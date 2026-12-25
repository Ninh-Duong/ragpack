# Implementation Plan: See, copy and delete pack data

**Branch**: `011-pack-storage` | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

**Status**: Approved by the user on 2026-12-25

## Summary

A new core module `storage.py` measures, copies and deletes packs; four commands expose it; the app shows the results on the scan result, pack, repositories and settings screens. Deletion moves the pack aside first, so a pack is either whole or clearly on its way out.

## Technical Context

**Language/Version**: Python ≥ 3.11, TypeScript 5

**Primary Dependencies**: unchanged; `shutil`, `os`

**Storage**: the layout of the data folder and the pack format do not change

**Testing**: pytest with real locked files on Windows; UI checks with a mocked sidecar

**Constraints**: functions ≤ 50 lines; no new Tauri permission (`dialog:allow-open` already covers picking a folder)

**Scale/Scope**: 1 new module; changes in `registry.py`, `cli.py`; app screens `repos.ts`, `pack.ts`, `settings.ts` and `writing.ts`

## Constitution Check

Constitution v1.1.0.

| Principle | Result |
|---|---|
| I. Spec First | Pass once the spec is approved; no code before that |
| II. Local-first | Pass: local file operations only |
| III. No secrets in packs | Pass: copies carry redacted pack files only, without `repo_path.json` |
| IV. Standard output | Pass: format unchanged |
| V. Simplicity | Pass: standard library; the write-back path filter is reused |
| VI. Agent-first | Pass: every command has `--json` |

## Where the data is

```text
<data folder>                       %LOCALAPPDATA%\ragpack-data on Windows
├── repos.json                      list shown on Repositories
├── settings.json                   settings (created on the first change)
└── packs
    └── <repo>-<hash>               one pack per repository
        ├── docs\                   documents: what "Documents only" copies
        ├── llms.txt, llms-full.txt index, and all documents in one file
        ├── findings.*, codemap.json, chunks.jsonl, vectors.npy, manifest.json
        └── repo_path.json, *.lock  this computer only: never copied
```

## Architecture & Data Flow

```mermaid
flowchart LR
  S["Scan result"] --> L["Path, size"]
  P["Pack screen"] --> L
  L --> C["Copy path"]
  L --> O["Open folder"]
  P --> E["Save a copy"]
  E --> T["Temporary folder at the destination"]
  T --> F["Renamed when complete"]
  R["Repositories: Remove"] --> K["Keep the data"]
  R --> D["Delete the data"]
  D --> G{"Pack, and not in use?"}
  G -- "no" --> X["Refused with the reason"]
  G -- "yes" --> M["Move aside, then delete"]
  M --> H{"Folder gone?"}
  H -- "yes" --> Y["Entry removed, space freed"]
  H -- "no" --> Z["Rest reported, entry kept"]
```

## Design Decisions

1. **Copy.** Files are copied into a temporary folder inside the chosen folder and renamed at the end; an error removes the temporary folder. The name is `<repo>-ragpack`, then `-2`, `-3`. "Documents only" copies `docs/` and `llms-full.txt` and writes `README.md` with links; the JSON header of each document is left out, because Markdown viewers show it as text. "Everything" copies all pack files except `repo_path.json`, lock files and temporary files.
2. **Local paths.** JSON files are parsed and every string goes through `exports._clean`; Markdown goes through `scrub_paths` and `redact_text`, the filter write-back uses. Filtering raw JSON text could break it.
3. **Delete.** Order: check that the folder has a pack manifest; refuse links; take `pack.run_lock` and release it; rename the folder to `<name>.deleting`; delete it, retrying for a few seconds; check that it is gone; then remove the list entry. The lock must be released first, because its file is inside the folder and Windows does not rename a folder with open files. For the same reason a run that starts in between makes the rename fail, so the usual failure leaves the pack complete and usable. For a pack in a folder chosen with `--out`, only the files ragpack writes are deleted (fixed names, the documents named in the manifest, locks), and folders only when they are then empty. Such a folder can hold the user's own files, also under `docs/`.
4. **One run per pack.** `pack.run_lock` is held by a scan, by a write run and while a copy is made.
5. **Forgotten packs.** `packs/*` without an entry in `repos.json`, including `*.deleting` folders left by a crash.
6. **Compatibility.** `repos --remove [--delete-pack]` stays; `pack_deleted` now tells the truth.
7. **Clipboard.** The app uses the browser clipboard on the click. If that is refused, the path is selected for Ctrl+C.

## Interface Contracts

See [contracts/cli.md](contracts/cli.md).

## App Changes

| Screen | Change |
|---|---|
| Scan result | "Saved in" with the path, Copy path, Open folder |
| Pack | The same line with size, and Save a copy (Documents only, Everything) |
| Repositories | Remove opens a dialog with two choices, path and size |
| Settings | New Storage card: data folder, total size, forgotten packs, missing data |

## Phases

1. `storage.py` with tests: size, copy, delete, forgotten packs.
2. Commands and the scan lock. Contract fixed first, so the app can be built in parallel.
3. App screens.
4. Docs (`desktop-app.md`, README), full tests, build and install, a check in the installed app.

Two agents can work at the same time after the contract: one on phases 1 and 2, one on phase 3.

## Risks & Mitigation

| Risk | Mitigation |
|---|---|
| Deleting the wrong folder | A pack manifest is required; links are not followed; the path is shown before confirming |
| Paid documents deleted by mistake | The dialog says that written documents must be written again, and offers Save a copy |
| Antivirus or an editor holds a file | Rename first; report what is left; the pack stays usable |
| An agent connected through MCP reads the pack while it is deleted | It gets "no pack found"; nothing is recreated |

## Relation to feature 010

Both change `cli.py` only lightly and `pack.ts` in different places. They can be built one after the other and shipped in one installer.
