# Contract changes: MCP tools (feature 005)

Base contract: [001 mcp-tools](../../001-ragpack-core/contracts/mcp-tools.md).

- `scan` result gains `steering_warnings`; pending briefs include `ragpack.toml` steering; extra pages appear as `pages/<id>`.
- `query(pack, question, k=5, max_tokens=None)`: hits gain `tokens`; budget as in the CLI.
- `read_file(pack, path, start=1, end=None, max_tokens=None)`: whole lines within the budget, then `… truncated: continue with start=<n>`.
- `write_back(pack, repo, root_pointer=False)`: agent files always; root line only when `root_pointer` is true.
