# Contract: writer commands and events

Extends feature 002's [sidecar contract](../../002-desktop-installer/contracts/sidecar-cli.md).

| Command | Output with `--json` |
|---|---|
| `ragpack writers` | `[WriterState]` in display order: `claude-code`, `own-model`, `none` |
| `ragpack settings set writer <id>` | updated settings |
| `ragpack scan <repo> [--writer <id>] --progress` | stage lines, write events, then the summary |
| `ragpack generate <pack> [--writer <id>] --progress` | write events, then `{"documents": [...]}` |

- `--writer` defaults to the setting. `--no-generate` equals `--writer none`. `generate` without `--progress` keeps its current output (a list).
- When a scan will write documents, a line `{"stage": "write docs", "status": "running", "elapsed", "pack", "total"}` comes first, so the app knows the pack even after a cancel.

Write event, one line each:

```json
{"event": "document", "doc_id": "architecture", "status": "running|written|failed|skipped", "done": 3, "total": 21, "error": "only when failed or skipped"}
```

- `done` counts documents that are written, failed or skipped.
- Writer problems never change the exit code of `scan`. `generate` exits 1 when the writer is not ready or another run holds the pack.
- No event, error or log contains repository text or account details.
