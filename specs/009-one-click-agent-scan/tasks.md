# Tasks: One-click scan with an AI agent

**Input**: [plan.md](plan.md), [data-model.md](data-model.md), [contracts/cli.md](contracts/cli.md)

Work packages A, B and C share no files and run in parallel. Tests come with the code of each task.

## Internal interface (A provides, B uses)

```python
# src/ragpack/writers.py
class WriterStopped(RuntimeError): ...   # ends the run: signed out, usage limit, program missing
class WriterFailed(RuntimeError): ...    # fails one document: time limit, empty answer, agent error
def states() -> list[dict]: ...          # [{"id", "name", "state", "hint"}]: claude-code, own-model, none
def state(writer_id: str) -> dict: ...   # one of them; ValueError for an unknown id
def claude_code(prompt: str) -> tuple[str, str | None]: ...  # (document text, model name when reported)
```

## A. Agent process (`writers.py`, `tests/test_writers.py`)

- [x] A1 Find `claude` (PATH, then known install folders; prefer the `.exe`); states with hints (FR-003)
- [x] A2 Sign-in check with `claude auth status`; account details never kept or printed
- [x] A3 `claude_code`: fixed flags, no tools, empty temporary folder, prompt on stdin, event stream read as it arrives (NFR-001)
- [x] A4 Time limits: 120 s without an event, 10 minutes in total
- [x] A5 Error mapping: signed out and usage limit stop the run; the rest fails one document
- [x] A6 Kill-on-close job object on Windows, process group elsewhere (FR-008); test with a real child process

## B. Run loop, commands, pack (`llm.py`, `cli.py`, `settings.py`, `pack.py`, `jsonio.py`, their tests)

- [x] B1 `settings.writer`; empty keeps today's behaviour (FR-001, FR-006)
- [x] B2 `llm.generate`: events, 3 workers for Claude Code, stop rules, retry with errors, large context, left-out files named (FR-004, FR-007, FR-009)
- [x] B3 One run per pack (non-blocking lock)
- [x] B4 `writers`, `scan --writer`, `generate --writer --progress` as in the contract (FR-010, FR-013)
- [x] B5 `writer` per document, kept on rescan; format 1.4; older packs load (FR-014)
- [x] B6 Mermaid blocks are not read as citations (FR-015)

## C. Desktop app (`app/src/`)

- [x] C1 New scan: writer cards with state, next step, privacy note; last choice preselected (FR-001, FR-003, FR-006)
- [x] C2 Progress per document, cancel, index after cancel (FR-007, FR-008)
- [x] C3 Pack: Write documents (n), "Not written" label (FR-011, FR-012)
- [x] C4 Texts in Settings and on the Agents screen; keyboard and screen reader (NFR-005)

## D. Integration

- [x] D1 Full tests and lint
- [x] D2 Docs: desktop app, pack format, README, security; sidecar contract link
- [x] D3 Real run with Claude Code on a sample repository; cancel check with real processes
- [x] D4 Build and install; app check
- [x] D5 Convergence against the spec
