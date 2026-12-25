# Convergence: One-click scan with an AI agent

Checked on 2026-12-25 against [spec.md](spec.md).

| Criterion | Evidence |
|---|---|
| AC-1 writer choice | `writers` command; installed app preselects Scan only at first use; UI checks for the saved choice |
| AC-2 one click | The installed app, driven end to end with the real Claude Code and a fresh data folder: scan and 4 of 4 documents after one press of Start scan |
| AC-3 progress and results | `tests/test_write_run.py`; same end-to-end run |
| AC-4 cancel and failures | Tests for sign-out, usage limit (assumed wording), time limits and stop rules; real cancel: three `claude` processes ended in 1.7 s |
| AC-5 continue a pack | UI checks with a mocked sidecar; `generate` tests |
| AC-6 command line, writer, checks | `tests/test_write_run.py`, `tests/test_writers.py` |
| AC-7 no tools | `tests/test_writers.py` checks the arguments |

## Open

- SC-002 was met on a very small sample (4 of 4). A complete run on a large repository has not been done.
- The real usage-limit message has not been seen; an unknown wording fails documents one by one instead of stopping the run.
- The code for macOS and Linux has not been run.
