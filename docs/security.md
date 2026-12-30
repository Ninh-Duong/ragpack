# Security

## What never enters a pack

- Files ignored by `.gitignore` (ragpack lists files with `git ls-files -co --exclude-standard`).
- Secret files by name: `.env`, `.env.*`, `*.pem`, `*.key`, `*.pfx`, `*.p12`, `id_rsa*`, `id_ed25519*`, `*.jks`, `*.keystore`, `credentials.json`, `.npmrc`, `.pypirc`, `.git-credentials`, `.netrc`, `.dockercfg`, `*.tfvars`, `*.tfstate`, `kubeconfig`.
- The pack itself, when `--out` is a folder of the repository.
- Secret values. A line holding a secret is replaced by `[REDACTED:<type>]` everywhere ragpack shows file content: `read_file`, prompts to a model, and every MCP result.

- Personal data in file content: an e-mail address becomes `<email>` and a phone number `<phone>`, wherever secrets are hidden. Addresses of reserved example domains stay readable. Names of people are not recognised, and a phone number is found only in a usual written form.

Lines are redacted when a scanner reports them or when a built-in pattern matches. The built-in patterns work even when gitleaks is not installed:

- private keys: the whole PEM block, from the `BEGIN … PRIVATE KEY` line to its `END` line (or the end of the file);
- token formats: AWS, GitHub, Slack, Anthropic, OpenAI, Stripe, Google API keys, npm tokens, JWTs and Azure storage `AccountKey=` values;
- credentials in URLs (`scheme://user:password@host`);
- PGP private-key blocks, base64-encoded PEM keys (kubeconfig `client-key-data`), Docker `"auth"` values, SendGrid keys, GitHub fine-grained tokens and Azure SAS signatures;
- assignments such as `password = "…"`, `password: hunter2hunter2`, `export API_KEY=…`, Dockerfile `ENV DB_PASSWORD …`, `--password …` flags and `<password>…</password>` when the value is a literal of 8 or more characters (6 for flags and XML).

Values that only refer to a secret stay readable, because they document configuration: `$VAR`, `${VAR}`, `os.environ[…]`, `os.getenv(…)`, `process.env.X`, `{{ template }}`, function calls, attribute paths (`self.token`), subscripts and type annotations, numbers and plain lowercase words such as `required`. When a scanner reports a range of lines (gitleaks `StartLine`–`EndLine`), every line of the range is redacted. Semgrep rules that report hard-coded credentials drive redaction like gitleaks. Lines are counted on `\n` only, as scanners count them. Documents written by an agent or a model through `write_doc` are redacted before they are stored (the result reports `redacted_lines`); code-map file summaries, every MCP value (before JSON encoding) and every write-back file are redacted too. Realistic sample credentials are redacted too: ragpack prefers a false positive to a leak.

### Values that cannot be secrets

The built-in rules that judge the name next to a value also look at the value. Only the line decides, so a scan, `read_file` and a prompt always agree. Every match on a line is judged, and a run of 10 or more characters mixing letters and digits keeps the line hidden, so a placeholder does not uncover a key beside it. These values are neither reported nor hidden:

| Value | Example | Condition |
|---|---|---|
| Placeholder or variable | `"<SET_BY_USER>"`, `${NAME}`, `$NAME`, `$(command)`, `{{ name }}`, `xxxxxxxx` | the whole value is one; also in flags, XML elements and URLs |
| Text for people | `"credentialsRequired": "Credentials required"` | several plain words, or a stand-in such as `your_dev_token` |
| Code | `max_tokens=max_output_tokens`, `admin_token=admin_token,`, `token: ActivityCall,` | an unquoted variable, count or type name |
| Keyword argument | `connect(password=db_password)` | no spaces around `=`, the value is a variable that names a secret, outside a string |
| Example URL | `https://user:pass@host` | user and password are both example words |

Text and code are cleared only for names with token or key; for a name ending in `credential` or `credentials`, only a sentence about credentials is, because its value is often a login. Code holds none of `@#!%^&~`. A name with `pass`, `pwd` or `secret` can hold a word or a sentence somebody chose, so `password = "changeme"` and a passphrase are still reported, and so is any value that looks random. A default inside a variable is a value: `${DB_PASSWORD:-…}` with 8 or more characters is reported. A value in backticks is judged like the same value without them.

A finding is a suspicion to check, not proof.

## No local paths

A pack never carries absolute paths of your machine. The manifest stores a hash of the repository location; scanner error messages, finding messages and documents written by an agent have the repository root replaced by `./` and any other absolute path by `<local-path>` (also Windows paths as WSL and Git Bash write them, and user names with a space); write-back applies the same filter to every file as a last guard. Only `repo_path.json`, which stays on your machine and is never written back, knows where the repository is.

## Repositories you do not trust

A repository can be prepared to attack whoever opens it, above all when it comes as a folder with its own `.git`, for example in a ZIP file. ragpack only reads it:

- Git runs without the commands a repository can name in its settings: file monitor, hooks and filters. Filters from your own Git settings, such as Git LFS, still work. Changes inside a submodule are not looked at.
- Git, the scanners, the agents and VS Code are taken from absolute folders of `PATH` (scanners from `assets/bin` first), never from the current folder.
- A cited file opens in VS Code, without a shell. Without VS Code its folder opens, because the default program of a script would run it.

This covers ragpack itself. Other programs, such as VS Code or Git in your terminal, follow their own rules.

## Scanners

| Check | Tool | Finds | Offline data |
|---|---|---|---|
| secrets | gitleaks (`--redact`) | leaked credentials | none |
| dependencies | OSV-scanner (`--offline-vulnerabilities`) | known-vulnerable packages | `assets/osv-db` |
| code | Semgrep (`--metrics off`) | risky code patterns | `assets/semgrep-rules` |

Binaries are looked up in `assets/bin` first, then on `PATH`. A missing or failing tool is recorded in `manifest.skipped_checks` and in the "Skipped checks" section of `security.md`; ragpack never reports a repository as clean when a check did not run.

OSV-scanner runs at most once per scan. Its result is kept while nothing it depends on changed: ragpack's version, the scanner, `assets/osv-db`, and every file that could name a package (all files except source code and Markdown; `setup.py` and Go files count too). It runs again when its last run failed, and on every scan of a repository with a nested repository or an `osv-scanner.toml`.

## Findings

`findings.json` holds `id, tool, type (secret|dependency|code), severity (critical|high|medium|low|info), path, line, end_line, rule, package, version, advisory, message, fix`, and `test_file: true` for a finding in a test file: a source-code file in a folder `test`, `tests`, `__tests__` or `testdata`, or named `test_*`, `*_test.*`, `*.test.*` or `*.spec.*`. Settings of a test environment do not count. In test files the rules that judge only the name next to a value (`generic-secret`, `secret-flag`, `xml-secret`, `url-credentials`) have severity `low`; known key formats and scanner findings keep theirs. The lines are hidden all the same, and `security.md` says "(test file)". Secret findings come from gitleaks' redacted report or the built-in patterns, so they carry location and type only.

## Exports

Each scan writes two standard files into the pack:

- `findings.sarif`: SARIF 2.1.0 for code-scanning tools. One run per tool that ran (gitleaks, osv-scanner, semgrep and `ragpack-builtin` for the built-in redaction patterns), including runs with no results. Results carry `ruleId`, `level` (critical/high → `error`, medium → `warning`, low/info → `note`), `message`, a location relative to `%SRCROOT%` (with `region` when a line is known) and `partialFingerprints["ragpack/v1"]`. There are no snippets and no line text; messages are redacted. A fingerprint is the SHA-256 of tool, rule, path, package and the finding's ordinal among equal findings in the same file, so it does not change when lines shift and never derives from a secret.
- `sbom.cdx.json`: a CycloneDX 1.5 SBOM built from the same osv-scanner run as the dependency findings (`--all-packages`), so it lists every package found and not only vulnerable ones, with every string path-scrubbed and redacted. A vulnerability has its id, link, severity, summary and the packages it affects; the full text is at the link. It needs osv-scanner in the profile (`standard`, `deep`) and installed, and at least one package. Otherwise `skipped_checks` lists `sbom` with the reason.

## Models and agents

With the default agent workflow, code reaches the agent only through redacted MCP results. When ragpack runs Claude Code (`--writer claude-code`), it switches off every tool and every configured MCP server, starts it in an empty folder and sends redacted text only, so text in the repository cannot make it run commands or change files; the process ends with ragpack. Account details of an agent are never shown or stored: ragpack tests only that a sign-in file exists, and messages about a run are fixed sentences. The one exception is the log of a failed agent check (`ragpack health`), where no code or prompt is involved. Secrets, tokens, e-mail addresses and the home folder are hidden in it, it has at most 100 lines and it is not stored. The process log of a run holds only relative paths, document ids and counts.

With `ragpack generate`, files are read through the same redaction before the prompt is built; the provider used is recorded in `manifest.writer`. Text from `ragpack.toml` is redacted and path-scrubbed before it is stored in `steering.json` or added to a brief.
