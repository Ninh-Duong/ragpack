"""Code map: languages, roles, entry points, symbols and modules; annotated folder tree."""

import re
import threading
from collections import defaultdict
from collections.abc import Collection
from pathlib import Path

from ragpack import graph, ingest, sql
from ragpack.paths import assets_dir
from ragpack.redact import clean

ENTRY_NAMES = {"main.py", "__main__.py", "cli.py", "app.py", "manage.py", "main.go", "main.rs",
               "index.js", "index.ts", "main.ts", "server.js", "program.cs", "main.java"}
CONFIG_NAMES = {"pyproject.toml", "setup.py", "setup.cfg", "package.json", "tsconfig.json",
                "cargo.toml", "go.mod", "pom.xml", "build.gradle", "makefile", "dockerfile",
                "docker-compose.yml", "requirements.txt", ".gitignore", ".editorconfig"}
DOC_EXT = {".md", ".rst", ".txt", ".adoc"}
GENERATED_NAMES = {"package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "go.sum", "packages.lock.json",
                   "gradle.lockfile", "bun.lockb"}  # lock files that do not end with .lock
_GENERATED = re.compile(r".+\.lock|.+\.min\.(?:js|mjs|cjs|css)|.+\.map|.+\.generated\..+")
DATA_EXT = {".csv", ".tsv", ".jsonl"}
LARGE_DATA_EXT = {".json", ".xml", ".sql"}  # data only when large: small ones are settings, schemas and migrations
LARGE_DATA_BYTES = 50 * 1024
MODULE_FILES = 200  # a larger folder is split into modules of its subfolders
MODULE_SPLITS = 3
NO_CONTENT = ("generated", "data")  # roles whose content no prompt carries
_MAIN_GUARD = re.compile(r"""^if __name__ == (?:"__main__"|'__main__')""", re.M)


_local = threading.local()


def _pack():
    """One parser pack per thread: the native Pack must be used and dropped on the thread that made it
    (the MCP server runs tools on worker threads)."""
    if not hasattr(_local, "pack"):
        import tree_sitter_language_pack as tslp
        parsers = assets_dir() / "parsers"
        config = tslp.PackConfig(cache_dir=str(parsers)) if parsers.is_dir() else None
        pack = tslp.pack_with_config(config)
        _local.pack = (pack, set(pack.downloaded_languages()))
    return _local.pack


def detect_language(path: str) -> str | None:
    import tree_sitter_language_pack as tslp
    try:
        return tslp.detect_language_from_path(path)
    except Exception:
        return None


def role(path: str, size: int = 0) -> str:
    """What a file is for, from its path; `size` in bytes tells large data files from small settings files."""
    low = path.lower()
    name = low.rsplit("/", 1)[-1]
    suffix = Path(name).suffix
    if name in GENERATED_NAMES or _GENERATED.fullmatch(name):
        return "generated"
    if suffix in DATA_EXT or (suffix in LARGE_DATA_EXT and size > LARGE_DATA_BYTES and name not in CONFIG_NAMES):
        return "data"
    if low.startswith(".github/workflows/") and suffix in (".yml", ".yaml"):
        return "config"
    if "/test" in f"/{low}" or name.startswith("test_") or ".test." in name or ".spec." in name:
        return "test"
    if name in CONFIG_NAMES or name.endswith((".toml", ".yaml", ".yml", ".ini", ".cfg")):
        return "config"
    if suffix in DOC_EXT or low.startswith("docs/"):
        return "docs"
    if low.startswith((".github/", "scripts/")):
        return "build"
    return "source" if detect_language(path) else "other"


def _flatten(items, out, parent=None):
    for it in items:
        kind = str(it.kind).lower()
        if parent and kind == "function":
            kind = "method"
        out.append({"name": it.name or "", "kind": kind,
                    "line_start": it.span.start_line + 1, "line_end": it.span.end_line + 1})
        _flatten(it.children, out, it.name)


def parse_source(text: str, language: str | None) -> tuple[list[dict], list[str]]:
    """(symbols, import names) from one parse; both empty when no parser is installed for the language."""
    if language == "sql":
        return sql.parse(text)
    pack, installed = _pack()
    if not language or language not in installed:
        return [], []
    # ponytail: the custom-cache Pack is the native object and needs the native config class;
    # revisit if tree-sitter-language-pack exposes a public converter.
    from tree_sitter_language_pack import _native
    try:
        result = pack.process(text, _native.ProcessConfig(language=language))
    except Exception:
        return [], []
    out: list[dict] = []
    _flatten(result.structure, out)
    return [s for s in out if s["name"]], graph.import_names([i.source for i in result.imports], language)


def symbols(text: str, language: str | None) -> list[dict]:
    """Classes, functions and methods; empty when no parser is installed for the language."""
    return parse_source(text, language)[0]


def first_comment(text: str) -> str:
    """First docstring or leading comment line, as a one-line summary of the file."""
    m = re.search(r'^\s*(?:"""|\'\'\'|/\*\*?|#+|//+|--)\s*(.+)', text[:2000], re.M)
    return m.group(1).strip().strip('"\'*/ ')[:200] if m else ""


def _role(path: str, text: str, language: str | None) -> str:
    """role() with the content of SQL files: a long procedure is code, a file of rows is data."""
    if language != "sql":
        return role(path, len(text.encode("utf-8")))
    return "data" if sql.mostly_inserts(text) else role(path)


def file_entry(repo: Path, path: str) -> dict:
    return entry_from_text(path, ingest.decode((repo / path).read_bytes()))


def entry_from_text(path: str, text: str, parse: bool = True) -> dict:
    """Code-map entry of one file; with parse=False symbols are skipped and the entry says so (`parsed: false`).

    `import_names` are the module names the file imports, as written; `assemble` resolves them to `imports`."""
    lang = detect_language(path)
    name = path.rsplit("/", 1)[-1].lower()
    syms, names = parse_source(text, lang) if parse else ([], [])
    entry = {"path": path, "language": lang, "summary": first_comment(clean(text[:2000])),
             "lines": text.count("\n") + (not text.endswith("\n") and bool(text)),
             "role": _role(path, text, lang),
             "entry_point": name in ENTRY_NAMES or (lang == "python" and bool(_MAIN_GUARD.search(text))),
             "symbols": syms, "import_names": names}
    if not parse:
        entry["parsed"] = False
    return entry


def module_of(path: str, names: Collection[str] = ()) -> str:
    """The module of a file: its deepest folder among `names` (module_names of the code map), else by the folder rule."""
    parts = path.split("/")
    for depth in range(len(parts) - 1, 0, -1) if names else ():
        if (folder := "/".join(parts[:depth])) in names:
            return folder
    if len(parts) == 1:
        return "(root)"
    if parts[0] in {"src", "lib", "packages", "apps"} and len(parts) > 2:
        return f"{parts[0]}/{parts[1]}"
    return parts[0]


def module_names(cmap: dict) -> set[str]:
    return {m["name"] for m in cmap.get("modules", [])}


def _split(name: str, paths: list[str]) -> dict[str, list[str]]:
    """Files of a large module by subfolder; files beside the subfolders stay in it. One lone subfolder is passed over."""
    folder = name
    while True:
        out = defaultdict(list)
        for p in paths:
            rest = p[len(folder) + 1:].split("/")
            out[f"{folder}/{rest[0]}" if len(rest) > 1 else name].append(p)
        if len(out) != 1 or name in out:
            return dict(out) if len(out) > 1 + (name in out) else {name: paths}
        folder = next(iter(out))


def modules_of(paths: list[str]) -> dict[str, list[str]]:
    """{module name: files}: the folder rule, with folders of more than MODULE_FILES files split at most 3 times."""
    groups = defaultdict(list)
    for p in paths:
        groups[module_of(p)].append(p)
    for _ in range(MODULE_SPLITS):
        split = {}
        for name, files in groups.items():
            split.update(_split(name, files) if len(files) > MODULE_FILES and name != "(root)" else {name: files})
        if len(split) == len(groups):
            break
        groups = split
    return dict(groups)


def _dir_stats(entries: list[dict]) -> dict:
    stats: dict[str, dict] = defaultdict(lambda: {"files": 0, "lines": 0, "languages": set(), "roles": set()})
    for e in entries:
        parts = e["path"].split("/")[:-1]
        for i in range(len(parts) + 1):
            s = stats["/".join(parts[:i])]
            s["files"] += 1
            s["lines"] += e["lines"]
            s["roles"].add(e["role"])
            if e["language"]:
                s["languages"].add(e["language"])
    return stats


def _marks(e: dict) -> str:
    marks = [m for m, on in (("entry point", e["entry_point"]), (e["role"], e["role"] != "source")) if on]
    return f" ({', '.join(marks)})" if marks else ""


def render_tree(codemap: dict) -> str:
    """Annotated folder tree in Markdown, with a Mermaid graph of modules."""
    entries = codemap["files"]
    stats = _dir_stats(entries)
    lines = ["Every folder and file of the repository, with its size in lines and its role.", "", "## Folder tree", ""]
    seen: set[str] = set()
    for e in sorted(entries, key=lambda e: e["path"]):
        parts = e["path"].split("/")
        for depth in range(1, len(parts)):
            d = "/".join(parts[:depth])
            if d not in seen:
                seen.add(d)
                s = stats[d]
                langs = ", ".join(sorted(s["languages"])) or "no code"
                lines.append(f"{'  ' * (depth - 1)}- **{parts[depth - 1]}/**: {s['files']} files, "
                             f"{s['lines']} lines; {langs}; roles: {', '.join(sorted(s['roles']))}")
        lines.append(f"{'  ' * (len(parts) - 1)}- `{parts[-1]}`: {e['lines']} lines{_marks(e)} [{e['path']}]")
    lines += ["", "## Modules", "", "```mermaid", "graph TD", '  repo["repository"]']
    for i, m in enumerate(codemap["modules"]):
        lines.append(f'  repo --> m{i}["{m["name"]}<br/>{m["files"]} files, {m["lines"]} lines"]')
    lines += ["```", ""]
    return "\n".join(lines + graph.render_dependencies(codemap))


def build_codemap(repo: Path, files: list[str]) -> dict:
    return assemble([file_entry(repo, f) for f in files])


def assemble(entries: list[dict]) -> dict:
    """The code map from file entries: imports resolved to files, modules sorted by size, then the entries."""
    graph.resolve(entries)
    module = {p: name for name, paths in modules_of([e["path"] for e in entries]).items() for p in paths}
    groups = defaultdict(list)
    for e in entries:
        groups[module[e["path"]]].append(e)
    tested = {module[p] for e in entries if e["role"] == "test" for p in [e["path"], *e["imports"]]}
    modules = [{
        "name": name, "path": name if name != "(root)" else "",
        "files": len(es), "lines": sum(e["lines"] for e in es),
        "languages": sorted({e["language"] for e in es if e["language"]}),
        "entry_points": [e["path"] for e in es if e["entry_point"]],
        "has_tests": name in tested,
        "depends_on": sorted({module[t] for e in es for t in e["imports"]} - {name}),
    } for name, es in groups.items()]
    modules.sort(key=lambda m: -m["lines"])
    return {"modules": modules, "files": entries}
