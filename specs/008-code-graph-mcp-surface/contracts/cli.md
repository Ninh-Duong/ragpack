# Contract changes: CLI (feature 008)

Base contract: [001 cli](../../001-ragpack-core/contracts/cli.md).

| Command | Arguments | Output | Exit |
|---|---|---|---|
| `ragpack impact` (new) | `<pack> [--base REV] [--json]` | text: changed files, modules, documents, importers; `--json`: the impact object | 0 ok; 1 invalid base, git failure or unknown pack |

A base that starts with `-` must be written `--base=<value>` to reach ragpack, which then refuses it.
