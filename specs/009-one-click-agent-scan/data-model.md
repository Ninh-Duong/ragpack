# Data Model: One-click scan with an AI agent

**Setting** (`settings.json`): `writer` is `""` (no choice yet), `"none"`, `"claude-code"` or `"own-model"`.

**WriterState** (output only): `id`, `name`, `state` (`ready`, `not-found`, `not-configured`), `hint` (next step, empty when ready).

**DocumentEntry** (manifest and frontmatter, format 1.4): gains `writer`:

| Writer | Value |
|---|---|
| Claude Code | `{"kind": "agent", "name": "claude-code", "model": "<as reported>"}` |
| Own model | `{"kind": "own-model", "provider": "...", "model": "..."}` |
| Agent through MCP | `{"kind": "agent"}` |

Entries without `writer` (older packs) stay valid.

**Document status in a run**:

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> running
  running --> written: saved after checks
  running --> failed: timeout, empty answer or bad citations twice
  queued --> skipped: run stopped (signed out, usage limit)
  running --> skipped: run stopped
```

`failed` and `skipped` are never stored: the manifest entry stays `pending` or `stale`.
