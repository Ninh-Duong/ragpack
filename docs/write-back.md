# Write-back

`ragpack writeback <pack> <repo>` (or MCP `write_back`) writes a `.patch` file next to the pack. It changes nothing in the repository: you review the patch and apply it yourself.

```sh
ragpack writeback path/to/repo path/to/repo
git -C path/to/repo apply --check <patch>
git -C path/to/repo apply <patch>
```

Every path in the patch is under `ragpack/.ai-context/`; nothing is added at the repository root:

- the pack's text files: `manifest.json`, `codemap.json`, `findings.json`, `docs/`, `chunks.jsonl`, `llms.txt`, `llms-full.txt`, `eval/report.json`
- `AGENTS.md`: a short guide telling agents to start from `llms.txt`; `CLAUDE.md` imports it (`@AGENTS.md`)

Not included: `vectors.npy` (binary; rebuild with `ragpack index`) and `repo_path.json` (machine-specific). When files from an earlier write-back exist, the patch contains only the differences.
