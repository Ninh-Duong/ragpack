# ragpack

ragpack scans a Git repository on your computer and builds a **RAG Pack**: a folder of knowledge about the code that AI agents can search and people can read.

## What it does

- **Documents**: overview, architecture, usage, operations and one page per module, written by an AI you choose. Claims name the file and lines they come from.
- **Code map**: files, symbols, modules and how they depend on each other.
- **Security findings**: leaked secrets and vulnerable packages, also as SARIF and an SBOM.
- **Search**: by keyword and by meaning, on your computer.
- **Chat** (experimental): ask about the code; every answer is checked against its sources.
- **People** (experimental): who knows which module, and a handover for one person.
- **MCP server**: Claude Code, Codex and other agents use the pack directly.

## Install

You need [Git](https://git-scm.com), Python 3.11 or newer and [uv](https://docs.astral.sh/uv/).

```sh
git clone https://github.com/Ninh-Duong/ragpack.git
cd ragpack
uv sync
uv run python scripts/fetch_assets.py   # recommended: scanners, vulnerability data, search model, code parsers
```

The last step downloads about 500 MB once. Without it a scan still works, but it skips the scanners and searches by keyword only.

**Desktop app (Windows):** there is no download yet. Build the installer yourself with `pwsh scripts/build_installer.ps1`; see [docs/installer.md](docs/installer.md) for what it needs.

## Use

Run the commands in the ragpack folder. `REPO` is the path of the repository to scan.

```sh
uv run ragpack scan REPO --writer none               # 1. scan only, no AI
uv run ragpack query REPO "how do I run the tests?"  # 2. search
uv run ragpack writers                               # 3. which AI can write the documents
uv run ragpack generate REPO --writer claude-code    # 4. write them; uses your Claude plan
```

| To | Command | More |
|---|---|---|
| Scan faster or deeper | `ragpack scan REPO --profile quick` (or `standard`, `deep`) | [Profiles](docs/scan-profiles.md) |
| Ask a question | `ragpack chat REPO "where is the login checked?" --source claude-code` | [Chat](docs/chat.md) |
| See which models can answer | `ragpack sources` | [Sources](docs/sources.md) |
| See who knows which module | `ragpack person list REPO` | [People](docs/people.md) |
| Find outdated documents, also in CI | `ragpack check REPO --exit-code` | [Freshness](docs/freshness.md) |
| See what your changes affect | `ragpack impact REPO` | [MCP tools](docs/mcp-tools.md) |
| Add the pack to the repository as a patch | `ragpack writeback REPO REPO` | [Write-back](docs/write-back.md) |
| Write a skill for agents (needs the `conventions` document) | `ragpack skill REPO --out FOLDER` | [Write-back](docs/write-back.md#a-skill-of-its-own) |
| Tell ragpack what matters | a `ragpack.toml` in the repository | [Steering](docs/ragpack-toml.md) |
| Find, copy or delete packs | `ragpack storage`, `ragpack copy REPO FOLDER` (an existing folder), `ragpack delete REPO` | [Desktop app](docs/desktop-app.md) |

Put `uv run` before each command. `ragpack COMMAND --help` shows all options.

### Connect an AI agent

`ragpack connect claude-code` adds ragpack to Claude Code; `ragpack clients` lists the others. For any other MCP client, add:

```json
{"mcpServers": {"ragpack": {"command": "uv", "args": ["--directory", "PATH_OF_RAGPACK", "run", "ragpack", "mcp"]}}}
```

Then ask the agent to scan the repository and write the pending documents.

## Privacy

Scans and search run on your computer, and packs are stored outside the repository. Code is sent to an AI provider only when you choose a model or connect an agent. Before that, ragpack hides secrets, e-mail addresses and phone numbers that it recognises; it can miss some. See [docs/security.md](docs/security.md).

## Status

Version 0.2.0, developed on Windows. Chat and People are new, and the quality of their answers has not been fully measured yet. Semgrep is not included: install it yourself, or its check is skipped.

All pages are in [docs/](docs/); start with [architecture](docs/architecture.md) or [development](docs/development.md).

## License

[MIT](LICENSE)
