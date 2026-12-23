"""Write-time checks: Mermaid syntax and node paths, and lexical support of claims by their cited lines.

Only certain Mermaid breakage is an error (the document is rejected); everything else is a warning.
Support warnings never block a write and never quote cited content.
"""

import re

from ragpack.index import tokens
from ragpack.pack import CITATION, FILE_EXTENSION

DIAGRAMS = {
    "graph", "flowchart", "sequenceDiagram", "classDiagram", "classDiagram-v2", "stateDiagram", "stateDiagram-v2",
    "erDiagram", "journey", "gantt", "pie", "quadrantChart", "requirementDiagram", "gitGraph", "C4Context",
    "C4Container", "C4Component", "C4Dynamic", "C4Deployment", "mindmap", "timeline", "zenuml", "sankey-beta",
    "sankey", "xychart-beta", "xychart", "block-beta", "block", "packet-beta", "packet", "kanban",
    "architecture-beta", "architecture", "radar-beta", "treemap-beta", "treemap", "info",
}
STRICT = {"graph", "flowchart"}  # bracket and quote errors are certain only here
PAIRS = {")": "(", "]": "[", "}": "{"}
PATH_TOKEN = re.compile(r"(?<![\w/.-])\.?[\w.-]*/[\w./-]*")
STOP = set("""the and for with that this from are was were has have had not but you your its into onto over under then
than when what which who how why all any can may must should will would each per via also only more most other some
such these those they them their there here where while about after before between both does done just like used
using uses use one two get gets set sets new make makes made way ways""".split())
MAX_WARNINGS = 50


# ---------- Mermaid ----------

def blocks(body: str) -> list[list[str]]:
    """Lines of each fenced ```mermaid block."""
    out, current = [], None
    for line in body.splitlines():
        s = line.strip()
        if current is None and s.startswith("```") and s[3:].strip().lower() == "mermaid":
            current = []
        elif current is not None and s.startswith("```"):
            out.append(current)
            current = None
        elif current is not None:
            current.append(line)
    return out + ([current] if current is not None else [])


def _statements(lines: list[str]) -> list[str]:
    """Block lines without blank lines, %% comments or directives, and a leading --- frontmatter block."""
    kept = [s for s in (line.strip() for line in lines) if s and not s.startswith("%%")]
    if kept and kept[0] == "---":
        end = kept.index("---", 1) if "---" in kept[1:] else len(kept) - 1
        kept = kept[end + 1:]
    return kept


def _balanced(line: str, pairs: dict[str, str]) -> bool:
    stack = []
    for ch in line:
        if ch in pairs.values():
            stack.append(ch)
        elif ch in pairs and (not stack or stack.pop() != pairs[ch]):
            return False
    return not stack


def _line_problem(line: str, kind: str) -> str | None:
    if line.count('"') % 2:
        return "unbalanced double quotes"
    text = re.sub(r'"[^"]*"', "", line)
    if kind in STRICT:
        return None if _balanced(re.sub(r"(?<=\w)>", "[", text), PAIRS) else "unbalanced brackets"
    return None if _balanced(text, {")": "(", "]": "["}) else "unbalanced brackets"


def _path_warnings(lines: list[str], files, label: str) -> list[str]:
    folders = {f[:i + 1] for f in files for i, ch in enumerate(f) if ch == "/"}
    out = []
    for line in lines:
        text = re.sub(r"\w+://\S+", "", re.sub(r"<[^>]*>", " ", line))
        for token in PATH_TOKEN.findall(text):
            path = token.rstrip(".").removeprefix("./")
            if token.startswith("/") or not (path.endswith("/") or FILE_EXTENSION.search(path)):
                continue
            if path not in files and path.rstrip("/") + "/" not in folders:
                out.append(f"{label}: node path {path} is not a scanned file or folder")
    return out


def _check_block(lines: list[str], files, label: str) -> tuple[list[str], list[str]]:
    statements = _statements(lines)
    if not statements:
        return [f"{label}: empty diagram"], []
    kind = re.match(r"[\w-]*", statements[0]).group(0)
    if kind not in DIAGRAMS:
        return [f"{label}: unknown diagram type {statements[0].split()[0]!r}; start with graph, flowchart, "
                "sequenceDiagram, classDiagram, stateDiagram, erDiagram or another Mermaid type"], []
    errors, warnings = [], []
    for i, line in enumerate(statements[1:], 2):
        problem = _line_problem(line, kind)
        if problem:
            (errors if kind in STRICT else warnings).append(f"{label}, statement {i}: {problem}")
    return errors, warnings + _path_warnings(statements[1:], files, label)


def mermaid(body: str, files) -> tuple[list[str], list[str]]:
    """(errors, warnings) for every ```mermaid block of a document; `files` are the scanned paths."""
    errors, warnings = [], []
    for n, lines in enumerate(blocks(body), 1):
        e, w = _check_block(lines, files, f"mermaid block {n}")
        errors += e
        warnings += w
    return errors, warnings[:MAX_WARNINGS]


# ---------- claim support ----------

def terms(text: str) -> set[str]:
    return {t for t in tokens(text) if len(t) >= 3 and not t.isdigit() and t not in STOP}


def _shared(a: set[str], b: set[str]) -> bool:
    return bool(a & b) or any(min(len(x), len(y)) >= 4 and (x.startswith(y) or y.startswith(x)) for x in a for y in b)


def units(body: str) -> list[str]:
    """Sentences of paragraphs, list items and table rows, outside code fences and headings."""
    out, para, fence = [], [], False
    for line in body.splitlines() + [""]:
        s = line.strip()
        if s.startswith("```"):
            fence = not fence
        if fence or s.startswith("```") or not s or s.startswith("#") or s.startswith("|") \
                or re.match(r"^([-*+]|\d+\.)\s", s):
            out += re.split(r"(?<=[.!?])\s+(?=[A-Z*`])", " ".join(para)) if para else []
            para = []
            if not fence and (s.startswith("|") or re.match(r"^([-*+]|\d+\.)\s", s)):
                out.append(s)
        else:
            para.append(s)
    return [u for u in out if u.strip()]


def _excerpt(text: str) -> str:
    text = re.sub(r"^([-*+]|\d+\.)\s+|\*\(inferred\)\*", "", text.strip(" |"))
    text = re.sub(r"\s+([.,;:!?])", r"\1", re.sub(r"\s+", " ", text)).strip()
    return text if len(text) <= 60 else text[:60].rstrip() + "…"


def support(body: str, cited: dict[str, list[str]]) -> list[str]:
    """Warnings for cited sentences sharing no content word with their ranged citations (lines and path names)."""
    from ragpack.freshness import parse
    out = []
    for unit in units(body):
        ranged = [c for c in (m.group(0)[1:-1] for m in CITATION.finditer(unit))
                  if parse(c)[1] is not None and parse(c)[0] in cited]
        claim = terms(CITATION.sub(" ", unit))
        if not ranged or len(claim) < 2:
            continue
        evidence = set()
        for c in ranged:
            path, start, end = parse(c)
            evidence |= terms(" ".join(cited[path][start - 1:end]) + " " + path)
        if not _shared(claim, evidence):
            out.append(f'"{_excerpt(CITATION.sub("", unit))}" shares no terms with '
                       + ", ".join(f"[{c}]" for c in ranged))
    return out[:MAX_WARNINGS]
