# Contract changes: CLI (feature 003)

Base contract: [001 cli](../../001-ragpack-core/contracts/cli.md).

- **Removed** `ragpack list`; use `ragpack repos` (scanned repositories with status and pack path).
- `ragpack generate`: a document whose model reply stopped at the output token limit, or that the model refused, is reported with `error` and not saved; other documents continue. Exit code stays 0 when the run completes; the per-document result shows failures.
- `ragpack eval`: a model reply that is not a JSON array exits with code 1 and a one-line error.
- `ragpack query --json` hits gain `status`.
