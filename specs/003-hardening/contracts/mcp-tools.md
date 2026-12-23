# Contract changes: MCP tools (feature 003)

Base contract: [001 mcp-tools](../../001-ragpack-core/contracts/mcp-tools.md).

- **Removed** `profiles`. The `scan` tool description lists the profiles: `quick` (small, gitleaks only), `standard` (default), `deep` (all checks, largest limits).
- `query` hits gain `status: "current" | "stale"`; agents should verify stale hits with `read_file`.
- `write_doc` stores the body secret-redacted and returns `redacted_lines` (how many lines were replaced); version-like brackets (`[3.11]`) are not citations; uncited table rows are labeled `*(inferred)*`.
- `get_findings` entries gain `end_line`.
