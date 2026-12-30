"""File-level import graph: import names from the parse, best-effort resolution to files, PageRank, Mermaid."""

import posixpath
import re
from collections import defaultdict

from ragpack import sql

PY_FROM = re.compile(r"from\s+(\.*)([\w.]*)\s+import\s+(.+)", re.S)
QUOTED = re.compile(r"""["'`]([^"'`\n]+)["'`]""")
JS_LANGS = {"javascript", "typescript", "tsx", "jsx"}
JS_SUFFIXES = ("", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", "/index.ts", "/index.tsx", "/index.js", "/index.jsx")
DAMPING = 0.85
KEY_FILES = 10


# ---------- import names ----------

def _python_names(statement: str) -> list[str]:
    """Dotted names of one Python import statement; `from a import b` gives `a` and `a.b`."""
    s = " ".join(re.sub(r"#[^\n]*", "", statement).replace("(", " ").replace(")", " ").split())
    m = PY_FROM.match(s)
    if m:
        base = m.group(1) + m.group(2)
        items = [i.split(" as ")[0].strip() for i in m.group(3).split(",")]
        sep = "" if base.endswith(".") else "."
        return [base] + [f"{base}{sep}{i}" for i in items if i and i != "*"]
    if s.startswith("import "):
        return [i.split(" as ")[0].strip() for i in s[7:].split(",") if i.strip()]
    return []


def import_names(statements: list[str], language: str) -> list[str]:
    """Module names imported by a file, in first-seen order: dotted names for Python, quoted paths otherwise."""
    names: list[str] = []
    for st in statements:
        names += _python_names(st) if language == "python" else QUOTED.findall(st)
    return list(dict.fromkeys(n for n in names if n))


# ---------- resolution ----------

def _python_targets(name: str, importer: str) -> list[str]:
    """Candidate files for a Python name: relative to the importer's package, else from each ancestor folder,
    `src/` and `lib/` (nearest first)."""
    dots = len(name) - len(name.lstrip("."))
    rest = name[dots:].replace(".", "/")
    folder = posixpath.dirname(importer)
    if dots:
        for _ in range(dots - 1):
            folder = posixpath.dirname(folder)
        roots = [folder]
    else:
        roots, d = [], folder
        while True:
            roots.append(d)
            if not d:
                break
            d = posixpath.dirname(d)
        roots += ["src", "lib"]
    stems = [posixpath.join(r, rest) if rest else r for r in roots]
    return [c for st in stems for c in (f"{st}.py" if rest else None, posixpath.join(st, "__init__.py")) if c]


def _js_targets(name: str, importer: str) -> list[str]:
    if not name.startswith("."):
        return []  # packages from a registry are not repository files
    base = posixpath.normpath(posixpath.join(posixpath.dirname(importer), name))
    stems = [base] + ([base[: -len(ext)] + new for ext, new in ((".js", ".ts"), (".js", ".tsx")) if base.endswith(ext)])
    return [st + suffix for st in stems for suffix in JS_SUFFIXES]


def _go_targets(name: str, go_dirs: dict[str, list[str]]) -> list[str]:
    """Go files of the deepest folder whose path ends the import path (best effort without go.mod)."""
    hits = [d for d in go_dirs if d and name.endswith("/" + d)]
    return go_dirs[max(hits, key=len)] if hits else []


def _targets(entry: dict, name: str, paths: set[str], go_dirs: dict) -> list[str]:
    lang, path = entry.get("language"), entry["path"]
    if lang == "python":
        found = next((c for c in _python_targets(name, path) if c in paths), None)
        return [found] if found else []
    if lang in JS_LANGS:
        found = next((c for c in _js_targets(name, path) if c in paths), None)
        return [found] if found else []
    if lang == "go":
        return _go_targets(name, go_dirs)
    return []


def resolve(entries: list[dict]) -> None:
    """Set `imports` (sorted repository paths) on every entry from its `import_names`; unresolved names are ignored.
    `inferred_imports` are those among them that were a guess between equal names (SQL)."""
    paths = {e["path"] for e in entries}
    go_dirs: dict[str, list[str]] = defaultdict(list)
    for p in sorted(paths):
        if p.endswith(".go") and not p.endswith("_test.go"):
            go_dirs[posixpath.dirname(p)].append(p)
    defined = sql.index(entries)
    for e in entries:
        e.pop("inferred_imports", None)  # an entry reused from the last scan
        if e.get("language") == "sql":
            _resolve_sql(e, defined)
            continue
        found = {t for n in e.get("import_names", []) for t in _targets(e, n, paths, go_dirs)}
        e["imports"] = sorted(found - {e["path"]})


def _resolve_sql(entry: dict, defined: dict) -> None:
    found = [t for n in entry.get("import_names", []) if (t := sql.target(n, entry["path"], defined))]
    entry["imports"] = sorted({path for path, _ in found})
    if guessed := sorted({path for path, _ in found} - {path for path, certain in found if certain}):
        entry["inferred_imports"] = guessed


# ---------- ranking ----------

def edges(cmap: dict) -> dict[str, list[str]]:
    """{file: files it imports} for every file of the code map (empty lists for packs without a graph)."""
    return {f["path"]: f.get("imports", []) for f in cmap["files"]}


def importers(cmap: dict) -> dict[str, list[str]]:
    """{file: sorted files that import it}."""
    out: dict[str, list[str]] = defaultdict(list)
    for src, targets in sorted(edges(cmap).items()):
        for t in targets:
            out[t].append(src)
    return dict(out)


def pagerank(graph: dict[str, list[str]], damping: float = DAMPING, iterations: int = 100) -> dict[str, float]:
    """PageRank by power iteration: rank flows from an importer to the files it imports. Deterministic."""
    nodes = sorted(set(graph) | {t for ts in graph.values() for t in ts})
    if not nodes:
        return {}
    n = len(nodes)
    rank = dict.fromkeys(nodes, 1 / n)
    for _ in range(iterations):
        dangling = sum(rank[v] for v in nodes if not graph.get(v))
        new = dict.fromkeys(nodes, (1 - damping) / n + damping * dangling / n)
        for v in nodes:
            out = graph.get(v, [])
            for t in out:
                new[t] += damping * rank[v] / len(out)
        done = sum(abs(new[v] - rank[v]) for v in nodes) < 1e-12
        rank = new
        if done:
            break
    return rank


def ranked(cmap: dict) -> list[str]:
    """Files by PageRank, highest first; ties (and packs without a graph) in path order."""
    rank = pagerank(edges(cmap))
    return sorted(rank, key=lambda p: (-round(rank[p], 12), p))


# ---------- rendering ----------

def render_dependencies(cmap: dict) -> list[str]:
    """Markdown lines: a Mermaid graph of module dependencies and the most imported files."""
    modules = cmap["modules"]
    ids = {m["name"]: f"m{i}" for i, m in enumerate(modules)}
    arrows = [f'  {ids[m["name"]]}("{m["name"]}") --> {ids[d]}("{d}")'  # round nodes: [x] would read as a citation
              for m in modules for d in m.get("depends_on", []) if d in ids]
    lines = ["## Module dependencies", ""]
    if arrows:
        lines += ["```mermaid", "graph LR", *arrows, "```", ""]
    else:
        lines += ["No imports between modules were resolved.", ""]
    by = importers(cmap)
    top = [p for p in ranked(cmap) if by.get(p)][:KEY_FILES]
    if top:
        lines += ["## Most imported files", ""]
        lines += [f"- `{p}`: imported by {len(by[p])} files [{p}]" for p in top] + [""]
    return lines
