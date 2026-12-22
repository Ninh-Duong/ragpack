# Security

## What never enters a pack

- Files ignored by `.gitignore` (ragpack lists files with `git ls-files -co --exclude-standard`).
- Secret files by name: `.env`, `.env.*`, `*.pem`, `*.key`, `*.pfx`, `*.p12`, `id_rsa*`, `id_ed25519*`, `*.jks`, `*.keystore`, `credentials.json`, `.npmrc`, `.pypirc`.
- Secret values. A line holding a secret is replaced by `[REDACTED:<type>]` everywhere ragpack shows file content: `read_file`, prompts to a model, and every MCP result.

Lines are redacted when gitleaks reports them or when a built-in pattern matches (private key headers, AWS, GitHub, Slack, Anthropic and OpenAI token formats, and `password|secret|token|api_key = "<8+ chars>"`). The built-in patterns work even when gitleaks is not installed. Sample credentials are redacted too: ragpack prefers a false positive to a leak.

## No local paths

A pack never carries absolute paths of your machine. The manifest stores a hash of the repository location; scanner error messages, finding messages and documents written by an agent have the repository root replaced by `./` and any other absolute path by `<local-path>`; write-back applies the same filter to every file as a last guard. Only `repo_path.json`, which stays on your machine and is never written back, knows where the repository is.

## Scanners

| Check | Tool | Finds | Offline data |
|---|---|---|---|
| secrets | gitleaks (`--redact`) | leaked credentials | none |
| dependencies | OSV-scanner (`--offline-vulnerabilities`) | known-vulnerable packages | `assets/osv-db` |
| code | Semgrep (`--metrics off`) | risky code patterns | `assets/semgrep-rules` |

Binaries are looked up in `assets/bin` first, then on `PATH`. A missing or failing tool is recorded in `manifest.skipped_checks` and in the "Skipped checks" section of `security.md`; ragpack never reports a repository as clean when a check did not run.

## Findings

`findings.json` holds `id, tool, type (secret|dependency|code), severity (critical|high|medium|low|info), path, line, rule, package, version, advisory, message, fix`. Secret findings come from gitleaks' redacted report or the built-in patterns, so they carry location and type only.

## Models and agents

With the default agent workflow, code reaches the agent only through redacted MCP results. With `ragpack generate`, files are read through the same redaction before the prompt is built; the provider used is recorded in `manifest.writer`.
