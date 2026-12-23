# Contract changes: CLI (feature 007)

Base contracts: [001 cli](../../001-ragpack-core/contracts/cli.md), [003 changes](../../003-hardening/contracts/cli.md).

- **New** `ragpack check <pack> [--exit-code] [--json]`: compares the pack with the repository as it is now (through the stored repository location, without rescanning). Reports stale documents with reasons, broken citations (file no longer scanned or missing, lines outside the file) and moved citations (content found at other lines; the next scan re-anchors them). Never prints file content.
  - Exit code 0 when the run completes. With `--exit-code`: 1 when a document is stale or a citation is broken. Errors keep the usual codes (1 user error such as an unknown pack, 2 internal failure).
  - `--json`: `{ok, documents, fresh, stale: [{doc_id, reasons}], broken_citations: [{doc_id, citation, reason}], moved_citations: [{doc_id, citation, now}]}`.
  - CI usage: `ragpack scan <repo> --no-generate && ragpack check <repo> --exit-code`.
