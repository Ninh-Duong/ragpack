# Quickstart: Agent-standard outputs and token budgets

```sh
cat > path/to/repo/ragpack.toml <<'TOML'
focus = "The payment flow and its failure handling"
instructions = "Name the retry limits and timeouts with their sources."
language = "en"

[[pages]]
id = "data-model"
title = "Data model"
brief = "Tables, their relations and migrations."
TOML

ragpack scan path/to/repo --json        # steering_warnings, pending pages/data-model
# write documents (agent via MCP, or: ragpack generate path/to/repo)
ragpack query path/to/repo "how are payments retried" --max-tokens 400
ragpack writeback path/to/repo path/to/repo --root-pointer
git -C path/to/repo apply --check <patch>
```

Check:

1. The patch adds `ragpack/.ai-context/{AGENTS.md,CLAUDE.md,SKILL.md,rules/*.md}` and one line to the root `AGENTS.md`.
2. `findings.sarif` in the pack opens in a SARIF viewer; no snippet or secret value inside.
3. `sbom.cdx.json` exists when osv-scanner is installed; else `skipped_checks` lists `sbom`.
4. `llms.txt` shows token counts per document.
