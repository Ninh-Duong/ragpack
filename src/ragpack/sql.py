"""SQL files: the objects they define and the names they use, by pattern. No parser reads all dialects of a repository."""

import re
from bisect import bisect_right
from collections import defaultdict

_PART = r"(?:\[[^\]\n]{1,128}\]|\"[^\"\n]{1,128}\"|`[^`\n]{1,128}`|[A-Za-z_][\w$#]*)"  # bounded: endless lines exist
_NAME = rf"({_PART}(?:\s*\.\s*{_PART}?){{0,3}})"
DEFINE = re.compile(r"\b(create(?:\s+or\s+(?:alter|replace))?|alter)\s+"
                    r"(?:global\s+|temp(?:orary)?\s+|materialized\s+|unique\s+)*"
                    r"(table|proc(?:edure)?|view|function|trigger|type|sequence|synonym)\s+"
                    rf"(?:if\s+(?:not\s+)?exists\s+)?{_NAME}", re.I)
USE = re.compile(r"\b(?:from|join|apply|exec(?:ute)?(?:\s+@\w+\s*=)?|references|into|update|merge(?:\s+into)?"
                 rf"|truncate\s+table|call|on)\s+{_NAME}", re.I)
CALL = re.compile(rf"({_PART}\s*\.\s*{_PART})\s*\(")
CTE = re.compile(rf"(?:\bwith|,)\s+({_PART})(?:\s*\([^()]*\))?\s+as\s*\(", re.I)
COMMENT = re.compile(r"('(?:[^']|'')*')|--[^\n]*|/\*.*?\*/", re.S)
BATCH_END = re.compile(r"(?im)^[ \t]*GO[ \t]*(?:\d+[ \t]*)?;?[ \t]*$")
INSERT_LINE = re.compile(r"(?i)\s*(?:insert\b|values\b|\(.*\)\s*[,;]?\s*$|select\s+(?:n?'|\d|null)|union\s+all"
                         r"|set\s+identity_insert|go\b)")
KINDS = {"proc": "procedure"}
MOSTLY = 0.6  # share of lines that insert rows


def _without_comments(text: str) -> str:
    """Comments become blanks, so every line keeps its number; strings stay, because they can hold dynamic SQL."""
    return COMMENT.sub(lambda m: m[0] if m[1] else re.sub(r"[^\n]", " ", m[0]), text)


def parts(name: str) -> list[str]:
    """The parts of a name in lower case without quotes: [Shop].dbo.[Orders] is shop, dbo, orders."""
    return [p.strip("[]\"`").lower() for p in re.findall(_PART, name)]


def _plain(name: str) -> str:
    return ".".join(p.strip("[]\"`") for p in re.findall(_PART, name))


def _symbols(text: str, starts: list[int]) -> list[dict]:
    """Defined objects with their lines: up to the next definition or the end of the batch."""
    line = lambda at: bisect_right(starts, at)  # noqa: E731
    found = list(DEFINE.finditer(text))
    ends = [m.start() for m in BATCH_END.finditer(text)]
    out = []
    for m, following in zip(found, [*(n.start() for n in found[1:]), len(text)], strict=False):
        kind = KINDS.get(m[2].lower(), m[2].lower())
        # A changed table is defined elsewhere; a changed procedure holds its whole body.
        kind = "table change" if kind == "table" and m[1].lower() == "alter" else kind
        batch = bisect_right(ends, m.end())
        end = min(following, ends[batch] if batch < len(ends) else len(text))
        body = text[m.start():end].rstrip()
        out.append({"name": _plain(m[3]), "kind": kind, "line_start": line(m.start()),
                    "line_end": line(m.start() + max(len(body) - 1, 0))})
    return out


def parse(text: str) -> tuple[list[dict], list[str]]:
    """(symbols, names used) of an SQL file. Names of temporary tables, variables and WITH queries are left out."""
    text = _without_comments(text)
    starts = [0, *(m.end() for m in re.finditer("\n", text))]
    symbols = _symbols(text, starts)
    local = {parts(m[1])[-1] for m in CTE.finditer(text)}
    # The name in ALTER TABLE leads to the file that creates the table.
    names = [_plain(m[1]) for pattern in (USE, CALL) for m in pattern.finditer(text)]
    names += [s["name"] for s in symbols if s["kind"] == "table change"]
    return symbols, list(dict.fromkeys(n for n in names if n and n.lower() not in local
                                      and not parts(n)[-1].startswith("__")))  # bookkeeping of a migration tool


def mostly_inserts(text: str) -> bool:
    """A seed or dump: its rows are data, not code."""
    lines = [line for line in text.split("\n") if line.strip()]
    return len(lines) > 5 and sum(bool(INSERT_LINE.match(line)) for line in lines) / len(lines) >= MOSTLY


# ---------- resolution ----------

def index(entries: list[dict]) -> dict[str, list[tuple[str, list[str]]]]:
    """{last part of a name: [(file, all parts)]} of the objects SQL files define."""
    out = defaultdict(list)
    for e in entries:
        if e.get("language") == "sql":
            for s in e["symbols"]:
                if s["kind"] != "table change" and (p := parts(s["name"])):
                    out[p[-1]].append((e["path"], p))
    return dict(out)


def _shared_folders(a: str, b: str) -> int:
    count = 0
    for x, y in zip(a.split("/")[:-1], b.split("/")[:-1], strict=False):
        if x != y:
            break
        count += 1
    return count


def target(name: str, user: str, defined: dict) -> tuple[str, bool] | None:
    """(file that defines a name, certain) as seen from the file `user`; None when no file does.

    Equal names are told apart by the database in the name, then by the nearest folder. What is still equal, such as
    a procedure that several migrations create again, goes to the last file by name and is not certain."""
    wanted = parts(name)
    found = defined.get(wanted[-1], []) if wanted else []
    if len(wanted) > 1 and wanted[-2]:
        found = [f for f in found if len(f[1]) < 2 or f[1][-2] == wanted[-2]]  # another schema
    if any(path == user for path, _ in found):
        return None
    paths = sorted({path for path, _ in found})
    if len(wanted) > 2 and (named := [p for p in paths if wanted[-3] in p.lower().split("/")[:-1]]):
        paths = named
    if not paths:
        return None
    nearest = max(_shared_folders(p, user) for p in paths)
    best = [p for p in paths if _shared_folders(p, user) == nearest]
    return best[-1], len(best) == 1
