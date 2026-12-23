# Quickstart: verify feature 007

```bash
uv run ruff check
uv run pytest -q
uv run pytest -q tests/test_freshness.py tests/test_validate.py
```

Manual walk-through on any small git repository:

1. `uv run ragpack scan path/to/repo --profile quick --no-generate`
2. Write a document through MCP `write_doc` (or `pack.write_doc` in Python) citing a range, for example `Run it with make run [Makefile:6-7].` The result carries `support_warnings`, `diagram_warnings` and `diagram_errors`; the frontmatter of `docs/ops.md` carries `anchors`.
3. `uv run ragpack check path/to/repo --exit-code` → exit 0, every written document fresh.
4. Insert two lines at the top of `Makefile`. `ragpack check` reports the citation as moved (exit 0). Rescan: the document stays `written` and now cites `Makefile:8-9`.
5. Edit line 8 of `Makefile`. `ragpack check --exit-code` exits 1 and lists the document as stale; a rescan marks it `stale` with `stale_citations`.
6. Write a document with a block starting `grpah TD`: `write_doc` returns `ok: false` and a diagram error.

CI step:

```bash
ragpack scan . --profile quick --no-generate && ragpack check . --exit-code
```
