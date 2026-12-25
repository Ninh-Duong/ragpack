# Contract: storage commands

All commands take `--json`. Errors: exit code 1 and `{"error": "<reason>"}` on stdout. `<pack>` is a pack folder or a repository path.

| Command | Output with `--json` |
|---|---|
| `ragpack storage` | `{"data_dir": path, "bytes": n, "packs": [PackInfo], "missing": [{"path", "name", "pack", "exists": bool}]}` |
| `ragpack storage <pack>` | `PackInfo` |
| `ragpack open-folder [<pack>]` | `{"opened": path}`; the data folder without an argument |
| `ragpack copy <pack> <folder> [--docs-only] [--open]` | `{"path", "files": n, "bytes": n, "not_written": n, "stale": n}`; with `--open` also `"opened": false` when the folder could not be shown |
| `ragpack delete <pack> [--yes]` | `{"deleted": true, "bytes": n, "kept"?: [names], "entry_kept"?: true}`; on failure exit 1 with `{"error", "left": [names]}` |
| `ragpack repos --remove <path>` | unchanged: removes the list entry and keeps the data |
| `ragpack repos --remove <path> --delete-pack` | deletes the data first: `{"removed": true, "pack_deleted": bool}`; when that fails, exit 1 with `{"error", "left"}` and the entry stays |

`PackInfo`: `{"pack": path, "repo": name, "bytes": n, "documents": {status: n}, "listed": bool, "unfinished": bool, "outside": bool, "damaged": bool}`.

- `packs` holds every folder in `<data folder>/packs` and every listed pack stored elsewhere. `outside` marks a pack that is not directly in `<data folder>/packs`.
- `unfinished` marks what an interrupted deletion left (`*.deleting`). `damaged` marks another folder whose manifest is missing or unreadable, also a pack whose first scan is still running. `documents` is `{}` for both.
- `missing` holds list entries without a readable pack. `exists` is true when the folder is still there, but is not a pack that can be read.
- `kept` names the user's own files and folders in an outside folder, which therefore stays. It is left out when there are none.
- `entry_kept`: the data is deleted, but the repository list could not be changed. The exit code is 0. `repos --remove --delete-pack` then prints `{"removed": false, "pack_deleted": true, "entry_kept": true}`.
- `delete` is refused, and nothing is deleted, for a link, for a folder that holds `.git` or a repository of the list, and for a folder that does not look like a pack. A folder in the data folder without a manifest must have the name of a pack or hold a file only ragpack writes.
- `copy` refuses a pack without its search data (except with `--docs-only`), a destination inside the pack or the packs folder, and on Windows a copy with paths longer than 259 characters.
- `delete` also removes the list entry of the pack. It asks in a terminal, and needs `--yes` with `--json` or without a terminal.
- `error` of a failed deletion says that nothing was deleted, or names what is left.
- `--open` shows the new copy in the file manager. `open-folder` opens only packs and the data folder.
- `copy` and `delete` are refused while a scan or write run holds the pack; the error contains "another run".
