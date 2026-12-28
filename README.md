# ragpack

ragpack scans a local git repository and builds a **RAG Pack**: documents, a code map, security findings and a search index that AI agents read instead of re-reading the code. Everything runs on your machine; secrets are redacted before anything leaves the scanner.

## Install

On Windows, run `ragpack-setup.exe` (desktop app + CLI, everything bundled; see [docs/installer.md](docs/installer.md)). From source:

```sh
uv sync                      # from a clone
uv sync --extra claude       # optional: let ragpack write docs with Claude itself
```

Scanners and the embedding model are optional at development time; see [docs/development.md](docs/development.md).

## First scan

```sh
uv run ragpack scan path/to/repo --profile quick --writer claude-code   # or --writer none: scan only
uv run ragpack query path/to/repo "how do I run this project?"
```

Packs are kept outside the repository. To find, copy or delete one:

```sh
uv run ragpack storage                                      # where packs are, and their size
uv run ragpack copy path/to/repo path/to/folder --docs-only  # Markdown files to read elsewhere
uv run ragpack delete path/to/repo
```

## Ask questions

```sh
uv run ragpack sources                                      # which models can answer
uv run ragpack chat path/to/repo "where is the login checked?" --source claude-code
uv run ragpack person list path/to/repo                     # who knows which module
```

The model looks things up with ragpack's read-only tools, and ragpack checks the sources of its answer. See [docs/chat.md](docs/chat.md).

## Connect an AI agent (MCP)

Add this server to your MCP client, then ask the agent to scan the repository and write the pending documents:

```json
{"mcpServers": {"ragpack": {"command": "uv", "args": ["--directory", "<ragpack clone>", "run", "ragpack", "mcp"]}}}
```

## Documentation

See [docs/](docs/): architecture, pack format, freshness and `ragpack check`, MCP tools, scan profiles, security, retrieval, evaluation, write-back, chat and its sources, people, `ragpack.toml` steering, desktop app, installer, development.
