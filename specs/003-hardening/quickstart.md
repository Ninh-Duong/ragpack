# Quickstart: verify feature 003

```bash
uv sync --extra claude
uv run ruff check
uv run pytest
```

Manual secret check (values built at run time, never committed):

1. Create a temporary git repository containing: a `.py` file with a full PEM private-key block, `config.yml` with `password: hunter2hunter2`, a `postgres://admin:<pw>@db/app` URL, a Stripe `sk_live_…` key and a Google `AIza…` key.
2. `uv run ragpack scan <repo> --profile quick`
3. Search the pack folder for each value: no match.
4. `uv run ragpack query <repo> "password"` and MCP `read_file` on each file: only `[REDACTED:<type>]` lines.
5. `uv run ragpack writeback <repo> <repo>` and search the patch: no match.

Consistency: `uv run pytest tests/test_consistency.py -q` runs 8 parallel `write_doc` calls 20 times.
