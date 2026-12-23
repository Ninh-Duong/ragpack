# Research: Agent-standard outputs and token budgets

## R1 Token counting

- **Decision**: The bundled bge-small-en-v1.5 `tokenizer.json` (found under `assets/models/**/tokenizer.json`, fastembed's cache layout) loaded with `tokenizers.Tokenizer.from_file`; fallback `ceil(characters / 4)`.
- **Rationale**: `tokenizers` is already installed as a fastembed dependency (0.23 in the lock), and the file ships with the model asset, so no new dependency or download (Constitution II). The model asset is absent in tests and may be absent in a source checkout, so a deterministic estimate keeps output reproducible. Four characters per token is the common English rule of thumb for BPE/WordPiece tokenizers.
- **Alternatives**: `tiktoken` (new dependency, downloads encodings at run time: rejected); a word-count heuristic (less accurate for code); counting with the agent's own tokenizer (unknown to ragpack).

## R2 SARIF 2.1.0

- **Decision**: Minimal valid log: `version: "2.1.0"`, `$schema` (URL string only, never fetched), `runs[]` with `tool.driver.{name, informationUri, rules[]}`, `results[]` with `ruleId`, `ruleIndex`, `level`, `message.text`, `locations[].physicalLocation.{artifactLocation.{uri, uriBaseId: "%SRCROOT%"}, region.{startLine, endLine}}`, `partialFingerprints["ragpack/v1"]`, `properties.severity`. Run `originalUriBaseIds` declares `%SRCROOT%`.
- **Levels**: critical/high → `error`, medium → `warning`, low/info → `note`.
- **Fingerprint**: SHA-256 of `tool|rule|path|package|ordinal` where ordinal counts findings of the same tool, rule, path and package in line order. Stable when lines shift; changes only when findings are added or removed before it in the same file and rule. Never hashes line content (GitHub's `primaryLocationLineHash` hashes line text, which for secret findings would derive from the secret).
- **Validation**: tests check required properties of the SARIF 2.1.0 schema for log, run, tool, result, location; no network.

## R3 CycloneDX SBOM

- **Decision**: `osv-scanner scan source -r <repo> --format cyclonedx-1-5 --offline` with `OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY` set to the bundled DB, parsed as JSON via `security._run` (exit 128 with empty output = no package sources). Strings in the result are path-scrubbed and redacted before writing.
- **Check**: `osv-scanner scan source --help` for v2.2.3 lists `--format … cyclonedx-1-4, cyclonedx-1-5, spdx-2-3` and `--offline`.
- **Finding during implementation**: with the offline database missing, osv-scanner logs "could not load db" and still prints a valid but empty BOM (`components: []`), even though it found the packages. An empty BOM would claim "no dependencies", so a BOM without components is treated as skipped with a reason that names both causes.
- **Alternatives**: building CycloneDX from `findings.json` (no package inventory, only vulnerable packages: rejected); syft (another bundled tool: rejected).

## R4 Agent discovery files

- **AGENTS.md**: the cross-tool convention (Codex, Cursor, Copilot, Gemini CLI and others read it); short files work best, so ≤ 200 lines.
- **CLAUDE.md**: Claude Code reads `CLAUDE.md` and resolves `@path` imports; `@AGENTS.md` avoids duplicate content.
- **SKILL.md**: Agent Skills format: YAML frontmatter `name` (lowercase letters, digits, hyphens, ≤ 64) and `description` (≤ 1024, says what and when), Markdown body, progressive disclosure through referenced files. The `.ai-context` folder is the skill; `docs/` are its references.
- **Rule files**: Cursor rules use frontmatter `description`, `globs`, `alwaysApply`; Claude Code path-scoped rules use `paths`. One file carries both so it can be copied to either tool folder.
- **Root pointer**: a single line keeps the change reviewable and reversible; an `@` import in CLAUDE.md lets Claude Code load the guide automatically.

## R5 Steering file

- **Decision**: `ragpack.toml` at the repository root, read with `tomllib` (stdlib since 3.11). Keys: `focus`, `instructions`, `language`, `[[pages]]`. Limits: 2,000 characters per text (cut with a warning), 10 pages. Stored redacted in `steering.json` so briefs and the own model read the same snapshot without touching the repository again.
- **Alternatives**: YAML (needs a dependency), keys in `pyproject.toml` (not language-neutral for non-Python repositories).

## R6 Baseline

`uv run pytest -q` before the feature: 125 passed.
