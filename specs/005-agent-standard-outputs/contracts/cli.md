# Contract changes: CLI (feature 005)

Base contract: [001 cli](../../001-ragpack-core/contracts/cli.md).

- `ragpack query <pack> <question> [-k N] [--max-tokens N]`: hits gain `tokens`; with `--max-tokens`, summed hit tokens ≤ N, a first hit over budget is cut and has `truncated: true`. N ≤ 0 exits 1.
- `ragpack writeback <pack> <repo> [--patch P] [--root-pointer]`: the patch adds `AGENTS.md`, `CLAUDE.md`, `SKILL.md` and `rules/<module>.md` under `ragpack/.ai-context/`; `--root-pointer` also adds one line to the root `AGENTS.md` (or `CLAUDE.md`, or a new `AGENTS.md`). Output gains `root_pointer` (the root file changed, or null).
- `ragpack scan`: the result gains `steering_warnings`; `skipped_checks` may list `sbom`.
