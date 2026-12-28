# Implementation Plan: Choose the AI agent, its account, model and effort

**Branch**: `013-agent-config` | **Date**: 2026-12-28 | **Spec**: [spec.md](spec.md)

**Scope**: stage A (Claude Code). Stages B and C get their own section after the trial.

## Constitution Check

Constitution v1.1.0.

- **I**: spec before code.
- **II**: nothing is downloaded at run time. Tests use a fake agent program and stay offline.
- **III**: prompts are built from redacted text as before. Progress, log and check output hold no code, prompt, answer or account data.
- **IV**: packs stay deterministic. The tokens used are an optional part of the writer entry of format 1.6, which is not released yet.
- **V**: no run-time dependency. Three small modules: `progress.py`, `usage.py`, `health.py`.
- **VI**: unchanged for agents that read a pack.

## Findings about Claude Code

Tried without a model request (0 turns, no cost):

- The control request `initialize` lists the models and their efforts, in 2.1.153 and in newer versions. Its answer also holds account data, which is dropped at once.
- The control request `get_usage` is refused by 2.1.153 and answered by newer versions, where `rate_limits` can be null. Both cases show "Unknown".
- Modern sign-in data is a file in the profile folder. ragpack tests only that the file exists. On macOS it is in the keychain, so there the state is unknown until the check asks the agent.

## Design Decisions

1. **Default account.** An empty profile means "the environment as it is", the former behaviour. A chosen folder is passed as `CLAUDE_CONFIG_DIR` and removes `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN`.
2. **Session.** `writers.ClaudeCode(choice)` is a context manager with `ask(prompt)`. Input is `stream-json`, so stdin stays open and the correction is a second `ask`. If the session is gone, the whole prompt is sent again as before.
3. **Percentage in the core.** `progress.py` turns finished work into a percentage, so Python tests cover it. The app only shows it.
4. **One output lock.** `_emit` prints under a lock, so progress events may come from any thread. Document events stay on the calling thread.
5. **One call for models and usage.** Both come from one short agent process.
6. **Documents.** Without `--docs` the command line and the app use the same default selection. `--docs all` writes every pending document.
7. **No new agent layer.** One agent does not need an abstraction; stage C adds it if an agent passes.

## Interfaces

### Python

```python
# settings.py
settings.agent(agent_id) -> {"profile": str, "model": str, "effort": str}   # filled with "", "", "low"
settings.set_agent(agent_id, profile=None, model=None, effort=None) -> same  # None keeps a value; ValueError if invalid

# writers.py
EFFORTS = ("low", "medium", "high", "xhigh", "max")
AGENTS = ("claude-code",)
@dataclass(frozen=True) class Choice: profile = ""; model = ""; effort = "low"
writers.choice(agent_id, profile=None, model=None, effort=None) -> Choice    # saved defaults, then overrides; validates
writers.state(writer_id, choice=None) -> {"id", "name", "state", "hint"}     # choice None: saved defaults
writers.profiles(agent_id) -> [{"path", "name", "signed_in": bool | None}]   # first: path "", "Default account"
with writers.ClaudeCode(choice, on_step=None) as agent:
    answer = agent.ask(prompt)          # Answer(text, model, tokens); on_step("sent") and on_step("receiving")
# tokens: {"input": int, "output": int} of the whole session so far, or None
class SessionLost(WriterFailed)         # a second ask is not possible

# usage.py
usage.read(agent_id, profile="") -> {"id", "profile", "state": "ok" | "unknown", "hint", "read_at",
    "limits": [{"name", "left": int | None, "resets_at": ISO 8601 UTC | None}],
    "models": [{"id", "name", "description", "efforts": [str]}]}             # never raises for agent problems

# health.py
health.checks(on_check=None) -> [check]
# check: {"id", "name", "state": "ready" | "not-found" | "not-configured" | "failed", "default": bool,
#   "profile": folder name, "version", "usage": "ok" | "unknown", "step": "" | "program" | "version" | "profile" |
#   "sign-in" | "model", "hint", "log": [str], "exit_code": int | None, "time": ISO 8601 UTC}

# progress.py
Progress(emit, documents: bool, scan: bool)
#   .scan(item, step, done=None, total=None) / .write(...) / .index(done, total) / .finish()

# llm.py
llm.documents(pack) -> [{"id", "status", "tokens": int, "selected": bool}]
llm.generate(pack, provider, model=None, on_event=None, docs=None, choice=None, progress=None, **kw)
#   docs None: every pending or stale document; unknown id: ValueError; a written id is written again
```

### Commands (all with `--json`)

| Command | Output |
|---|---|
| `agents` | `{"default": writer id or "", "agents": [{"id", "name", "provider", "single_account", "profiles", "defaults"}]}`; starts no process |
| `agents set <id> [--profile P] [--model M] [--effort E]` | the saved defaults of the agent |
| `usage <id> [--profile P]` | `usage.read` |
| `health [--progress]` | per check `{"event": "check", ...check}`, then `{"version", "default", "checks": [...]}` |
| `documents <pack>` | `llm.documents` |
| `scan`, `generate` | new: `--agent-profile`, `--agent-model`, `--effort`, `--docs default\|all\|id,id` |

The default agent is the existing setting `writer` (`settings set writer <id>`).

### Progress event

`{"event": "progress", "stage": "scan" | "write" | "index", "item", "step", "done", "total", "percent"}`

| Stage | item | step |
|---|---|---|
| scan | `files` | `reading`, `ok` |
| scan | `gitleaks`, `osv-scanner`, `semgrep` | `running`, `ok`, `skipped`, `reused` |
| scan, index | `vectors` | `running`, `ok` |
| write | document id | `preparing`, `sent`, `receiving`, `checking`, `correcting`, `written`, `failed`, `skipped` |

- `percent` is a whole number that never falls. 100 is sent only by `finish()`, after everything else succeeded.
- Scan parts: files 40%, checks 30%, vectors 30%. Parts of a document: sent 10%, receiving 20%, checking 80%, ended 100%.
- `reading` and `running` with a count are limited to 5 events per second and stage; other steps are always sent.

### App

```ts
// picker.ts
export interface Selection { writer: Writer; profile?: string; model?: string; effort?: string; docs?: string[] }
// writing.ts
startScan(folder: string, profile: string, sel: Selection): void
startWriting(pack: string, name: string, total: number, sel: Selection): void
// health.ts
export interface Check { id: string; name: string; state: string; default: boolean; profile: string; version: string;
  usage: string; step: string; hint: string; log: string[]; exit_code: number | null; time: string }
export function checks(): Check[]
export function checkOf(id: string): Check | undefined
export function watchHealth(el: HTMLElement, fn: () => void): void   // like watchRun
export function recheck(): Promise<void>
```

## File Ownership

| Part | Files |
|---|---|
| P1 agent core | `settings.py`, `writers.py`, `usage.py`, `health.py`; `test_writers.py`, `test_agent_settings.py`, `test_usage.py`, `test_health.py` |
| P2 run core | `progress.py`, `llm.py`, `pack.py`, `index.py`, `security.py`, `ingest.py`, `cli.py`; `test_write_run.py`, `test_progress.py`, `test_documents.py`, `test_agent_cli.py` |
| U1 run and start | `writing.ts`, `run-log.ts`, `health.ts`, `main.ts`, `index.html`, `run.css` |
| U2 choices | `picker.ts`, `usage.ts`, `write-form.ts`, `screens/scan.ts`, `screens/agents.ts`, `screens/pack.ts`, `ui.ts`, `styles.css` |

## Known Limits

- Offline, the installed Claude Code still says that it is signed in. Without readable usage the check cannot see a missing network; the run then stops with a clear reason.
- The estimate uses file sizes and four characters per token.
- AC-4 is open: the shape of real limits is tested with samples from the documentation only, because no agent version tried here returned numbers.
- AC-8 is open for "no network" only, for the reason above.

## Estimates (SC-003)

For ragpack itself: all 14 documents about 761,000 input tokens; the default selection of 9 documents about 550,000, which is 28% less.
