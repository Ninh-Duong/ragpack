# Development

## Setup

```sh
uv sync                     # runtime + dev dependencies
uv sync --extra claude      # optional: Claude support for `ragpack generate` / `ragpack eval`
uv run ruff check           # lint (rules and line length in pyproject.toml)
uv run pytest -n 8          # offline tests in 8 processes; scanners, embeddings and models are mocked
uv run pytest               # the same tests one after another
```

Tests that need the Python tree-sitter parser skip when it is not installed. To run them, fetch the parser once into the default cache: `uv run python -c "import tree_sitter_language_pack as t; t.pack_with_config(None).download(['python'])"`.

CI (`.github/workflows/test.yml`) runs ruff and pytest on Windows and Ubuntu with Python 3.11 and 3.13 for every push and pull request.

For `--provider claude`, sign in with `ant auth login` or set `ANTHROPIC_API_KEY`. The default model is `claude-opus-5-6` with server-side refusal fallback enabled; pass `--model` to change it. This model needs 30-day data retention; an organization with zero data retention uses `--model claude-opus-5-5`. Responses are streamed, with up to 64,000 output tokens (thinking included); a document whose answer stops at the output token limit, or that the model refuses, is reported with an `error` and not saved, and `generate` goes on with the next document. For `--provider ollama`, run Ollama locally; ragpack asks for a context window sized to the prompt (8,192 to 32,768 tokens), because Ollama's small default would silently cut the prompt.

## Assets (build time only)

ragpack never downloads at run time. `scripts/fetch_assets.py` fills `assets/` (git-ignored) once:

```sh
uv run python scripts/fetch_assets.py                 # everything
uv run python scripts/fetch_assets.py --only parsers,model
```

| Step | Puts in `assets/` |
|---|---|
| `gitleaks`, `osv` | scanner binaries in `bin/` (pinned versions in the script) |
| `osv-db` | offline vulnerability databases per ecosystem |
| `semgrep-rules` | the `p/default` rule set (Semgrep itself is installed by the packaging step) |
| `model` | an INT8 copy of the `BAAI/bge-small-en-v1.5` ONNX model, converted here with the development package `onnx` |
| `parsers` | tree-sitter parsers for 20 common languages |

`RAGPACK_ASSETS` points ragpack at another assets folder (the installer uses this); `RAGPACK_HOME` moves the data directory. If you point `RAGPACK_HOME` inside this repository, use `.ragpack/`, which is git-ignored.

Never commit generated data: `assets/`, `dist/`, `build/`, `.ragpack/`, `*.patch` and `*.ragpack-backup` are git-ignored, and `tests/test_local_paths.py` fails if any tracked file contains an absolute local path.

## Layout

See [architecture.md](architecture.md). Specs and plans live in `specs/`; the constitution in `.specify/memory/constitution.md`.

## Conventions

- Functions stay under 50 lines; standard library first; no new dependency without a spec reason.
- Tests build sample repositories in a temporary folder; no secret-shaped literal is committed (fake keys are built by concatenation).
