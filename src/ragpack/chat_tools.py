"""The read-only tools of the chat, tied to one pack, and the ledger of what they returned.

Agents reach them through `ragpack mcp --chat`; the loop for the Claude API and Ollama calls them directly. Every call
adds one line to the ledger, so an answer can be checked against what the model has really seen.
"""

import json
import re
import threading
from pathlib import Path

from ragpack import clients, search, tokens
from ragpack import pack as pk
from ragpack.freshness import parse
from ragpack.redact import redact_value

MAX_CALLS = 24  # of one question; the agent runs its own loop, so ragpack counts calls and not rounds
MAX_RESULT = 6000  # tokens of one result
MAX_ROWS = 50  # findings and modules in one result
NO_ROOM = "error: no room for this result. Answer from what you have."
_TEXT = {"type": "string"}


def _spec(name: str, description: str, required: tuple[str, ...] = (), /, **properties) -> dict:
    return {"name": name, "description": description, "input_schema": {
        "type": "object", "properties": properties, "required": list(required), "additionalProperties": False}}


SPECS = [
    _spec("search", "Search the documents, file cards and code of the repository. Give 1 to 4 short queries with different "
          "words: English key words and likely names of tables, functions or files. Results show their source lines.",
          ("queries",), queries={"type": "array", "items": _TEXT, "minItems": 1, "maxItems": 4},
          kind={"type": "string", "enum": list(search.KINDS), "description": "only documents, file cards or code"},
          module={**_TEXT, "description": "only this module"}),
    _spec("related", "Where a table, procedure, function or file is defined, what it uses and what uses it.",
          ("name",), name=_TEXT),
    _spec("get_doc", "One document of the pack in full, for example overview, architecture or modules/<name>.",
          ("doc_id",), doc_id=_TEXT),
    _spec("read_file", f"Numbered lines of a file of the repository, at most {pk.MAX_READ_LINES} in one call.",
          ("path",), path=_TEXT, start={"type": "integer", "minimum": 1}, end={"type": "integer", "minimum": 1}),
    _spec("get_findings", "Security findings of the scan.",
          min_severity={"type": "string", "enum": ["critical", "high", "medium", "low", "info"]}),
]
PEOPLE = _spec("people", "Who changed which module most and last, from the Git history. It is no ranking of people.",
               module={**_TEXT, "description": "only this module"})


def _numbered(hit: dict) -> str:
    """The code of a hit with line numbers, so that the model can cite a part of it."""
    head, code = hit["text"].split("\n", 1) if "\n" in hit["text"] else (hit["text"], "")
    start = parse(hit["citations"][0])[1] or 1
    return "\n".join([head, *(f"{i}: {line}" for i, line in enumerate(code.split("\n"), start))])


class Toolbox:
    def __init__(self, pack: Path, ledger: Path, people: bool = False):
        self.pack, self.ledger, self.people = Path(pack).resolve(), Path(ledger), people
        self._lock, self._calls = threading.Lock(), 0

    def specs(self) -> list[dict]:
        return [*SPECS, PEOPLE] if self.people else SPECS

    def server(self) -> list[str]:
        command, args = clients.server_command()
        return [command, *args, "--chat", str(self.pack), "--ledger", str(self.ledger), *(["--people"] if self.people else [])]

    def call(self, name: str, arguments: dict, room: int | None = None) -> str:
        """The result as redacted text; wrong input gives "error: ...", because the model can correct it.
        `room`: characters a result may have as JSON. The ledger only holds what is returned."""
        with self._lock:
            self._calls += 1
            if self._calls > MAX_CALLS:
                return "error: no more tool calls for this question; answer with what you have"
        if name not in {s["name"] for s in self.specs()}:
            return f"error: unknown tool {name!r}"
        try:
            text, sources, titles = getattr(self, f"_{name}")(**arguments)
        except (ValueError, TypeError, AttributeError) as e:
            return "error: " + (str(e) if type(e) is ValueError else "these arguments do not fit the tool")
        except OSError:  # its text holds a local path
            return f"error: {'this file' if name == 'read_file' else 'the pack'} cannot be read any more"
        text = redact_value(tokens.truncate(text, MAX_RESULT + 500))
        if room is not None and len(json.dumps(text, ensure_ascii=False)) > room:
            return NO_ROOM
        with self._lock, self.ledger.open("a", encoding="utf-8") as f:
            f.write(json.dumps(redact_value({"tool": name, "arguments": arguments, "sources": sources, "titles": titles})) + "\n")
        return text

    # --- each tool: (text, sources as [path, start, end], titles) ---

    def _search(self, queries: list[str], kind: str | None = None, module: str | None = None):
        if not isinstance(queries, list) or not all(isinstance(q, str) for q in queries) or not any(q.strip() for q in queries):
            raise ValueError("queries must be a list of 1 to 4 texts")
        hits = search.search(self.pack, queries, kind, module, max_tokens=MAX_RESULT)
        rows, sources, used = [], [], 0
        for h in hits:
            code = h["chunk_id"].startswith("code:")
            note = "".join([" (changed since the scan)" if h["status"] == "stale" else "",
                            f" ({h['via']})" if h["via"] != "match" else ""])
            row = f"### {h['chunk_id']}{note}\n{_numbered(h) if code else h['text']}"
            used += tokens.count(row)
            if rows and used > MAX_RESULT:  # line numbers count too
                break
            rows.append(row)
            sources += self._card(h) if h["chunk_id"].startswith("file:") else [
                parse(c) for c in h["citations"] if code or c in h["text"]]
        return "\n\n".join(rows) or "Nothing was found.", sources, [h["chunk_id"] for h in hits[:len(rows)]]

    def _card(self, hit: dict) -> list:
        """A file card shows the lines of its objects, so these can be cited too."""
        path = hit["citations"][0]
        return [[path, None, None], *([path, int(a), int(b)] for a, b in re.findall(r"\(lines (\d+)-(\d+)\)", hit["text"]))]

    def _related(self, name: str):
        found = search.related(self.pack, name)
        rows = []
        for key in ("defined_in", "uses", "used_by"):
            rows.append(f"{key}:" + ("" if found[key] else " nothing known"))
            for i in found[key]:
                lines = ":{}-{}".format(*i["lines"]) if i["lines"] else ""
                rows.append(f"- [{i['path']}{lines}]" + (f" {i['kind']}" if "kind" in i else "")
                            + ("" if i["certain"] else " (not certain)"))
            if left := found.get("left_out", {}).get(key):
                rows.append(f"- and {left} more")
        items = [i for key in ("defined_in", "uses", "used_by") for i in found[key]]
        return "\n".join(rows), [[i["path"], *(i["lines"] or [None, None])] for i in items], [i["path"] for i in items]

    def _get_doc(self, doc_id: str):
        from ragpack.mcp_server import _doc_text
        text = tokens.truncate(_doc_text(self.pack, doc_id), MAX_RESULT)
        known = pk.line_counts(self.pack)
        return text, [parse(m[0][1:-1]) for m in pk.CITATION.finditer(pk.without_diagrams(text)) if m[1] in known], [doc_id]

    def _read_file(self, path: str, start: int = 1, end: int | None = None):
        text = tokens.fit_lines(pk.read_file(self.pack, path, int(start), end and int(end)), MAX_RESULT)
        numbers = re.findall(r"(?m)^(\d+):", text)
        return text or "These lines are not in the file.", (
            [[path, int(numbers[0]), int(numbers[-1])]] if numbers else []), [path]

    def _get_findings(self, min_severity: str = "low"):
        from ragpack.security import SEVERITIES
        limit = SEVERITIES.index(min_severity)
        rows = [f for f in pk.load_json(self.pack, "findings.json", []) if SEVERITIES.index(f["severity"]) <= limit]
        # The citation comes first: "secret, <rule>: value" would look like a secret itself and be masked.
        text = "\n".join(f"- [{f['path']}{':' + str(f['line']) if f['line'] else ''}] {f['severity']}, {f['type']}, {f['rule']}"
                         + (" in a test file" if f.get("test_file") else "") for f in rows[:MAX_ROWS])
        more = f"\n- and {len(rows) - MAX_ROWS} more" if len(rows) > MAX_ROWS else ""
        return text + more or "There are no findings.", [
            [f["path"], f["line"], f.get("end_line") or f["line"]] for f in rows[:MAX_ROWS]], [f["path"] for f in rows[:MAX_ROWS]]

    def _people(self, module: str | None = None):
        from ragpack import people
        rows = {}
        for p in (people.load(self.pack) or {"people": []})["people"]:
            for m in p["modules"]:
                if module is None or m["name"] == module or m["name"].startswith(module + "/"):
                    line = f"{p['name']}: {m['commits']} commits, last {m['last']}"
                    rows.setdefault(m["name"], []).append((m["commits"], line))
        text = "\n".join(f"{name}\n" + "\n".join(f"- {row}" for _, row in sorted(own, reverse=True)[:3])
                         for name, own in sorted(rows.items())[:MAX_ROWS])
        return text or "Nothing is known about who changed this.", [], sorted(rows)[:MAX_ROWS]


def read_ledger(path: Path) -> list[dict]:
    """The calls so far; a line that is still being written is left for the next look."""
    text = Path(path).read_text(encoding="utf-8") if Path(path).is_file() else ""
    return [json.loads(line) for line in text.split("\n")[:-1] if line]
