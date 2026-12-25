# Contract: CLI

`ragpack <command> [options]`. Exit code 0 on success, 1 on user error (bad path, unknown pack), 2 on internal failure. Machine output with `--json`.

| Command | Purpose | Key options |
|---|---|---|
| `ragpack scan <repo>` | Deterministic scan: list, redact, security, code map, tree, security doc, index. Leaves model-written docs `pending`. | `--profile quick\|standard\|deep` (default standard), `--out <dir>` |
| `ragpack generate <pack>` | Write pending/stale docs with the own model. | `--provider claude\|ollama`, `--model <name>` |
| `ragpack index <pack>` | Rebuild chunks, vectors, `llms.txt`, `llms-full.txt`. | |
| `ragpack query <pack> "<question>"` | Hybrid search; prints top chunks with citations. | `-k 5` |
| `ragpack eval <pack>` | Self-evaluation with the own model (question generation + judge). | `--questions 20` |
| `ragpack impact <pack>` | Files changed in git against a base revision (default `HEAD`) plus untracked files, with their modules, affected documents and importing files (feature 008). | `--base <rev>` |
| `ragpack writeback <pack> <repo>` | Write `<pack-name>-ai-context.patch` next to the pack (paths under `ragpack/.ai-context/`). | `--patch <file>` |
| `ragpack check <pack>` | Report stale documents, broken and moved citations against the working tree (feature 007). | `--exit-code` (1 when stale or broken), `--json` |
| `ragpack repos` | Scanned repositories with status and pack path (replaces `list`, removed in feature 003). | `--remove <path>` keeps the data; `--delete-pack` deletes it first, and the entry stays when that fails |
| `ragpack storage [<pack>]` | Data folder, size of every pack, packs that are not in the list, entries without data (feature 011). | |
| `ragpack open-folder [<pack>]` | Show the data folder or a pack in the file manager. | |
| `ragpack copy <pack> <folder>` | Save a copy without local paths in a new folder `<repo>-ragpack`; nothing is overwritten. | `--docs-only`, `--open` |
| `ragpack delete <pack>` | Delete the data of a pack and its list entry; exit 1 when anything is left. The repository is not changed, and a folder that holds a repository is refused. | `--yes` (needed with `--json` or without a terminal) |
| `ragpack profiles` | Print scan profiles with limits and budgets. | |
| `ragpack mcp` | Run the MCP server on stdio. | |

`<pack>` is a pack folder or a repository path (resolved to its pack in the data directory).

The storage commands are described in [the contract of feature 011](../../011-pack-storage/contracts/cli.md). MCP has no tool for them.
