# Implementation Plan: Distil the repository and its people, and ask questions in a chat

**Branch**: `015-knowledge-chat` | **Date**: 2026-12-28 | **Spec**: [spec.md](spec.md)

## Constitution Check

Constitution v1.2.0, amended with this feature.

- **I**: spec before code.
- **II**: the chat sends redacted text to the source the user picked, and names its provider. Review comments are read from GitHub or Bitbucket only when the user asks (new in 1.2.0). Tests use fakes and stay offline.
- **III**: addresses and phone numbers are masked like secrets. Profiles of people exist only outside packs (new in 1.2.0).
- **IV**: pack format 1.7. Concept diagrams are made by code from checked data.
- **V**: no run-time dependency. The rejected parts are listed in the non-goals of the spec.
- **VI**: `concepts` and `conventions` are Markdown with the same frontmatter; the skill is a file agents read.

## Design Decisions

1. **One process per question.** The chat file holds the turns, and the last ones are sent with each question. So a model can be changed at any time, and nothing has to be resumed or kept alive.
2. **ragpack does the retrieval.** `search` runs keyword and vector search for all queries, fuses them, adds graph neighbours, drops duplicates and fits a budget. Every source gets the same quality; the model only writes queries, judges the evidence and answers.
3. **One toolbox, two ways in.** `chat_tools.Toolbox` holds the tools. Agents reach it through `ragpack mcp --chat`; the loop for the Claude API and Ollama calls it directly.
4. **Ledger.** Every tool call adds one JSON line to a file with the lines it returned. The check of an answer and the progress shown to the user both read it, so an agent cannot cite what it never saw.
5. **Names, not words.** The check compares names of code objects between claim and cited lines. Comparing words would fail for a Vietnamese answer about English code.
6. **Module names decide the module.** `module_of(path, names)` takes the deepest folder that is a module of the code map, else the old rule. Old packs and deleted files keep working.
7. **Code chunks have no vectors and a file of their own.** `code.jsonl` holds them, one line per file, so a rescan keeps the lines of unchanged files, `query` and its measurements stay as they are, and the code stays out of copies and write-back.
8. **People are folders outside packs.** Their id is a hash of the address, so no path or file holds an address.

## Interfaces

### Python

```python
# codemap.py
module_of(path: str, names: Collection[str] = ()) -> str      # names: module names of the code map
module_names(cmap) -> set[str]

# graph.py                                                     # entry keys, format 1.7
# "imports": [path]        resolved, as before; now also for SQL
# "inferred_imports": [path]   subset of imports whose target was a guess between equal names

# redact.py
mask_personal(text: str) -> str      # "<email>", "<phone>"; used by redact_text, so everywhere

# search.py
build_code(pack) -> int               # writes code.jsonl; called by index.build
code_chunks(pack) -> [chunk]          # {"id": "code:<path>:<start>-<end>", "doc": "code", "section": "<kind> <name>", "path", "module", ...}
search(pack, queries: list[str], kind: "docs"|"files"|"code"|None = None, module=None, k=10, max_tokens=6000) -> [hit]
# hit: {"chunk_id", "text", "citations", "score", "status", "tokens", "via": "match" | "neighbour of <path>"}
related(pack, name: str) -> {"name", "defined_in": [...], "uses": [...], "used_by": [...]}   # items {"path", "lines", "certain": bool}

# chat_tools.py
class Toolbox:
    def __init__(self, pack: Path, ledger: Path, people: bool = False)
    specs() -> [{"name", "description", "input_schema"}]        # JSON schema
    call(name: str, arguments: dict) -> str                      # redacted text; wrong input gives "error: ..."
    server() -> list[str]                                        # command line of the MCP server with the same tools
read_ledger(path) -> [{"tool", "arguments", "sources": [[path, start, end]], "titles": [str]}]

# agents.py: the five sources
SOURCES = ("claude-code", "antigravity", "codex", "claude-api", "ollama")
sources(on_source=None, only: str | None = None) -> [source]    # no prompt is sent
# source: {"id", "name", "provider", "state": "ready"|"not-found"|"not-configured"|"failed"|"hidden",
#          "hint", "note", "profiles": [{"path","name","signed_in"}], "models": [{"id","name","description","efforts"}]}
with session(source_id, choice: writers.Choice, instructions: str, toolbox, on_step=None) as s:
    s.ask(prompt) -> writers.Answer     # a second ask corrects; raises writers.WriterStopped, WriterFailed, SessionLost

# chat.py
answer(pack, question, choice, source, chat_id=None, people=False, on_event=None) -> turn
check(text, ledger, toolbox) -> [problem]                       # {"claim", "reason"}
chats(pack) / load(pack, id) / delete(pack, id | None) / rate(pack, id, turn, "right"|"wrong"|None)
evaluate(pack, source, choice, questions: Path | None) -> report

# concepts.py
build(reply: str, cmap) -> dict          # parsed and checked; ValueError with what is wrong
render(concepts: dict) -> str            # Markdown with citations and the Mermaid diagram
related_docs(pack, doc_id) -> [{"doc_id", "title", "why"}]

# people.py, reviews.py
people.scan(repo, cmap) -> map ; people.load(pack) ; people.study(pack, person_id, ask, comments) ; people.delete(pack, id | None)
reviews.host(repo) -> {"kind": "github"|"bitbucket", "owner", "name"} | None
reviews.comments(host, login, token, limit=500) -> [{"id", "path", "line", "text", "pr", "date"}]
```

### Files in the data folder

```
chats/<pack folder name>/<chat id>.json      {"id", "title", "created_at", "updated_at", "turns": [turn]}
people/<pack folder name>/map.json           {"revision", "people": [{"id", "name", "commits", "ai_commits", "first", "last",
                                              "modules": [{"name", "commits", "share", "last"}]}]}
people/<pack folder name>/<person id>/handover.md, SKILL.md, study.json
```

`turn`: `{"question", "text", "sources": [{"path", "start", "end"}], "problems": [{"claim", "reason"}], "searched": [str], "found": bool, "source", "provider", "model", "effort", "tokens", "seconds", "asked_at", "rating"}`. `found` is false when the answer says that the repository does not hold it.

### Commands (all with `--json`)

| Command | Output |
|---|---|
| `sources [--only ID] [--progress]` | per source `{"event": "source", ...source}`, then `{"sources": [...]}` |
| `chat <pack> [question] --source S [--profile P] [--model M] [--effort E] [--chat ID] [--people]` | events, then `{"event": "answer", "chat_id", "turn": index, ...turn}`. Without `question` one line of JSON, `{"question": "..."}`, is read from stdin |
| `chat <pack> --eval [--questions FILE] --source S ...` | the evaluation report |
| `chats <pack>` | `[{"id", "title", "updated_at", "turns", "source", "model", "effort"}]`, newest first |
| `chats <pack> --show ID` / `--delete ID` / `--delete-all` / `--rate ID TURN right\|wrong\|none` | the chat, or `{"ok": true}` |
| `skill <pack> --out FOLDER` | `{"path"}` |
| `person list <pack>` | `map.json` plus `"studied": bool`, `"tokens"` and `"you": bool` per person, and `"host"` |
| `person study <pack> <id> [--consent] [agent flags]` | `{"handover", "skill": bool, "reason"}`; refused without `--consent` for others |
| `person show <pack> <id>` / `person delete <pack> [<id>]` | `{"handover", "skill"}` / `{"ok": true}` |
| `settings set-token github\|bitbucket` / `remove-token ...` | the token is read from stdin; `{"set": bool}` |
| `scan`, `generate` | new flag `--light-model NAME` |
| `delete <pack> [--with-chats]` | as before; `storage` reports `"chats"` and `"people"` counts per pack |

Chat events: `{"event": "step", "kind": "sent"|"search"|"related"|"read"|"doc"|"findings"|"people"|"writing"|"checking"|"correcting", "text": str}`. A failure prints `{"error": str}` and exits 1, as every command does. Ending the process cancels the question; an unanswered question is not stored.

### MCP server for the chat

`ragpack mcp --chat <pack> --ledger <file> [--people]` serves only the toolbox:

| Tool | Arguments |
|---|---|
| `search` | `queries` (1 to 4), `kind`: `docs`, `files`, `code` (optional), `module` (optional) |
| `related` | `name`: table, procedure, function or file |
| `get_doc` | `doc_id` |
| `read_file` | `path`, `start`, `end` (at most 400 lines) |
| `get_findings` | `min_severity` |
| `people` | `module` (optional); only with `--people` |

## Parts and file ownership

| Part | Files |
|---|---|
| Core (T3 to T5) | `codemap.py`, `graph.py`, `redact.py`, `index.py`, `search.py`, `chat_tools.py`, `chat.py`, `mcp_server.py`, `cli.py` |
| Sources | `agents.py`, `writers.py`, `usage.py`, `health.py`, `settings.py` |
| App | `app/` |
| Concepts | `concepts.py`, `pack.py`, `llm.py`, `agentfiles.py` |
| People | `people.py`, `reviews.py` |

Each part brings its own tests and docs pages.
