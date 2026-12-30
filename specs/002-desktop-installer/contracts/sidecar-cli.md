# Contract: sidecar commands used by the app

The app runs the bundled `ragpack` executable and parses JSON from stdout. These commands extend feature 001's CLI ([contracts/cli.md](../../001-ragpack-core/contracts/cli.md)). Errors: exit code ≠ 0 and `{"error": "<reason>"}` on stdout.

| Command | Output |
|---|---|
| `ragpack scan <repo> --profile <p> --json --progress [--no-generate]` | one JSON line per stage `{"stage", "status", "elapsed"}`, then the summary object; the app cancels by killing the process. With an own model configured (and no `--no-generate`) a `write docs` stage follows `done` and the summary adds `documents: [{"doc_id", "ok", "error"?, "citation_errors"}]`; model errors never change the exit code |
| `ragpack generate <pack> [--provider] [--model] [--ollama-url] --json` | one result per document; defaults come from `settings.json` |
| `ragpack eval <pack> [--provider] [--model] [--ollama-url] --json` | evaluation report; defaults come from `settings.json` |
| `ragpack repos --json` | `[RepositoryEntry + status]` |
| `ragpack repos --remove <path> [--delete-pack] --json` | `{"removed": true, "pack_deleted": bool}`; `pack_deleted` is false when there was no data left. When the data cannot be deleted: exit 1, `{"error", "left"}`, and the entry stays |
| `ragpack storage [<pack>] --json` | data folder with all packs, or one `PackInfo` |
| `ragpack open-folder [<pack>] --json` | `{"opened": path}` |
| `ragpack copy <pack> <folder> [--docs-only] [--open] --json` | `{"path", "files", "bytes", "not_written", "stale"}` |
| `ragpack delete <pack> --yes --json` | `{"deleted": true, "bytes": n}`, with `"kept": [names]` when a folder chosen with `--out` stays because it holds other files, and `"entry_kept": true` when only the list entry could not be removed; on failure exit 1 and `{"error", "left"}` |
| `ragpack clients --json` | `[ClientConnection]` |
| `ragpack connect <client> --json` | `{"client", "status", "backup", "restart_needed": true}` |
| `ragpack disconnect <client> --json` | `{"client", "status"}` |
| `ragpack settings --json` | `ModelSetting` |
| `ragpack settings set <key> <value> --json` | updated `ModelSetting` |
| `ragpack settings set-key --json` (key on stdin) | `{"api_key_set": true, "last4": "abcd"}` |
| `ragpack settings remove-key --json` | `{"api_key_set": false}` |
| `ragpack show <pack> --json` | manifest, documents (text), tree, findings, eval report |
| `ragpack open-citation <pack> <path:line>` | opens the file at that line in VS Code, else its folder (feature 016) |

`<client>` is `claude-code`, `claude-desktop`, `codex` or `antigravity`.

The storage commands and `PackInfo` are defined in [feature 011](../../011-pack-storage/contracts/cli.md).
