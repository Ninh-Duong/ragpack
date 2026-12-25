# Security

## What never enters a pack

- Files ignored by `.gitignore` (ragpack lists files with `git ls-files -co --exclude-standard`).
- Secret files by name: `.env`, `.env.*`, `*.pem`, `*.key`, `*.pfx`, `*.p12`, `id_rsa*`, `id_ed25519*`, `*.jks`, `*.keystore`, `credentials.json`, `.npmrc`, `.pypirc`, `.git-credentials`, `.netrc`, `.dockercfg`, `*.tfvars`, `*.tfstate`, `kubeconfig`.
- Secret values. A line holding a secret is replaced by `[REDACTED:<type>]` everywhere ragpack shows file content: `read_file`, prompts to a model, and every MCP result.

Lines are redacted when a scanner reports them or when a built-in pattern matches. The built-in patterns work even when gitleaks is not installed:

- private keys: the whole PEM block, from the `BEGIN … PRIVATE KEY` line to its `END` line (or the end of the file);
- token formats: AWS, GitHub, Slack, Anthropic, OpenAI, Stripe, Google API keys, npm tokens, JWTs and Azure storage `AccountKey=` values;
- credentials in URLs (`scheme://user:password@host`);
- PGP private-key blocks, base64-encoded PEM keys (kubeconfig `client-key-data`), Docker `"auth"` values, SendGrid keys, GitHub fine-grained tokens and Azure SAS signatures;
- assignments such as `password = "…"`, `password: hunter2hunter2`, `export API_KEY=…`, Dockerfile `ENV DB_PASSWORD …`, `--password …` flags and `<password>…</password>` when the value is a literal of 8 or more characters (6 for flags and XML).

Values that only refer to a secret stay readable, because they document configuration: `$VAR`, `${VAR}`, `os.environ[…]`, `os.getenv(…)`, `process.env.X`, `{{ template }}`, function calls, attribute paths (`self.token`), subscripts and type annotations, numbers and plain lowercase words such as `required`. When a scanner reports a range of lines (gitleaks `StartLine`–`EndLine`), every line of the range is redacted. Semgrep rules that report hard-coded credentials drive redaction like gitleaks. Lines are counted on `\n` only, as scanners count them. Documents written by an agent or a model through `write_doc` are redacted before they are stored (the result reports `redacted_lines`); code-map file summaries, every MCP value (before JSON encoding) and every write-back file are redacted too. Sample credentials are redacted too: ragpack prefers a false positive to a leak.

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

`findings.json` holds `id, tool, type (secret|dependency|code), severity (critical|high|medium|low|info), path, line, end_line, rule, package, version, advisory, message, fix`. Secret findings come from gitleaks' redacted report or the built-in patterns, so they carry location and type only.

## Exports

Each scan writes two standard files into the pack:

- `findings.sarif`: SARIF 2.1.0 for code-scanning tools. One run per tool that ran (gitleaks, osv-scanner, semgrep and `ragpack-builtin` for the built-in redaction patterns), including runs with no results. Results carry `ruleId`, `level` (critical/high → `error`, medium → `warning`, low/info → `note`), `message`, a location relative to `%SRCROOT%` (with `region` when a line is known) and `partialFingerprints["ragpack/v1"]`. There are no snippets and no line text; messages are redacted. A fingerprint is the SHA-256 of tool, rule, path, package and the finding's ordinal among equal findings in the same file, so it does not change when lines shift and never derives from a secret.
- `sbom.cdx.json`: a CycloneDX 1.5 SBOM from `osv-scanner scan source --format cyclonedx-1-5 --offline`, with every string path-scrubbed and redacted. It needs osv-scanner in the profile (`standard`, `deep`) and installed, and the bundled OSV database (osv-scanner emits an empty BOM when the database is missing). Otherwise `skipped_checks` lists `sbom` with the reason.

## Models and agents

With the default agent workflow, code reaches the agent only through redacted MCP results. When ragpack runs Claude Code (`--writer claude-code`), it switches off every tool and every configured MCP server, starts it in an empty folder and sends redacted text only, so text in the repository cannot make it run commands or change files; the process ends with ragpack. With `ragpack generate`, files are read through the same redaction before the prompt is built; the provider used is recorded in `manifest.writer`. Text from `ragpack.toml` is redacted and path-scrubbed before it is stored in `steering.json` or added to a brief.
