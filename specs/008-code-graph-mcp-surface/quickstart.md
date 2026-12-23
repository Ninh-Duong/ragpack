# Quickstart: verify feature 008

```bash
uv run ruff check
uv run pytest -q tests/test_graph.py
uv run pytest -q
```

Manual check on any git repository with Python, JavaScript/TypeScript or Go code (the parser for the language must be installed):

```bash
ragpack scan <repo> --no-generate
ragpack impact <repo>                 # nothing changed yet
# edit a file that others import, then:
ragpack impact <repo> --json          # changed, modules, documents, importers
ragpack impact <repo> --base HEAD~3   # changes since a revision
```

Expected: `codemap.json` file entries have `imports`; modules have `depends_on`; `docs/tree.md` ends with `## Module dependencies` (a Mermaid graph) and `## Most imported files`; `impact` lists the edited file and the files that import it.

MCP: connect a client to `ragpack mcp`, list resources (`ragpack://packs`) and prompts (`write-pending-docs`), read `ragpack://packs/<pack folder>/docs/tree`, and call `get_doc(pack, "tree")` and `impact(pack)`.
