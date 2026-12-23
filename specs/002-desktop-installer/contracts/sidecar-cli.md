# Contract: sidecar commands used by the app

The app runs the bundled `ragpack` executable and parses JSON from stdout. These commands extend feature 001's CLI ([contracts/cli.md](../../001-ragpack-core/contracts/cli.md)). Errors: exit code ≠ 0 and `{"error": "<reason>"}` on stdout.

| Command | Output |
|---|---|
| `ragpack scan <repo> --profile <p> --json --progress [--no-generate]` | one JSON line per stage `{"stage", "status", "elapsed"}`, then the summary object; the app cancels by killing the process. With an own model configured (and no `--no-generate`) a `write docs` stage follows `done` and the summary adds `documents: [{"doc_id", "ok", "error"?, "citation_errors"}]`; model errors never change the exit code |
| `ragpack generate <pack> [--provider] [--model] [--ollama-url] --json` | one result per document; defaults come from `settings.json` |
| `ragpack eval <pack> [--provider] [--model] [--ollama-url] --json` | evaluation report; defaults come from `settings.json` |
| `ragpack repos --json` | `[RepositoryEntry + status]` |
| `ragpack repos --remove <path> [--delete-pack] --json` | `{"removed": true, "pack_deleted": bool}` |
| `ragpack clients --json` | `[ClientConnection]` |
| `ragpack connect <client> --json` | `{"client", "status", "backup", "restart_needed": true}` |
| `ragpack disconnect <client> --json` | `{"client", "status"}` |
| `ragpack settings --json` | `ModelSetting` |
| `ragpack settings set <key> <value> --json` | updated `ModelSetting` |
| `ragpack settings set-key --json` (key on stdin) | `{"api_key_set": true, "last4": "abcd"}` |
| `ragpack settings remove-key --json` | `{"api_key_set": false}` |
| `ragpack show <pack> --json` | manifest, documents (text), tree, findings, eval report |
| `ragpack open-citation <pack> <path:line>` | opens the file at that line in the system default editor |

`<client>` is `claude-code`, `claude-desktop`, `codex` or `antigravity`.
