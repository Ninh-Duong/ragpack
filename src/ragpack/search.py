"""Search for the chat: the code itself in chunks, several queries at once, graph neighbours, and who uses what.

Code chunks lie in code.jsonl, one line per file, beside the index of documents and file cards. They have no vectors:
embedding the code of a large repository takes minutes. The file stays on this computer, like the repository.
"""

import hashlib
import json
import re
import unicodedata
from collections import defaultdict
from pathlib import Path

from ragpack import graph, index, ingest, sql
from ragpack import pack as pk
from ragpack.codemap import NO_CONTENT, module_names, module_of
from ragpack.freshness import parse
from ragpack.redact import lines_of, mask_personal, redact_text
from ragpack.tokens import budget_hits
from ragpack.validate import STOP

CODE_FILE = "code.jsonl"
KINDS = ("docs", "files", "code")
CHUNK_CHARS = 1400  # about 400 tokens. ponytail: characters, not tokens; counting 10,000 chunks takes longer than cutting
MAX_LINE = 2 * CHUNK_CHARS  # of a longer line only the start is searched
DEPTH = 100  # files of one ranking that count
RANK_K = 10  # smaller than for query(): the first places of a ranking matter more when many rankings are joined
CODE_VOTES = 2
FULL = 3  # first files of a result that show more than one chunk
MAX_PER_FILE = 3  # chunks of one of them
QUESTION_WORDS = STOP | set("""a an as at be by do does did how i if in is it me my no of on or show so tell to us was we
which who whom whose why you your""".split())
NEIGHBOURS = 3  # chunks added from files next to the best results
MAX_ITEMS = 30  # of one list of related()


# ---------- code chunks ----------

def _cuts(lines: list[str], symbols: list[dict]) -> list[tuple[int, int]]:
    """Line ranges of a file: cut where an object starts, small neighbours joined, long ones cut again."""
    starts = sorted({1, *(s["line_start"] for s in symbols if s["line_start"] <= len(lines))})
    pieces = []
    for start, following in zip(starts, [*starts[1:], len(lines) + 1], strict=True):
        size, begin = 0, start
        for i in range(start, following):
            width = min(len(lines[i - 1]), MAX_LINE) + 1
            if size and size + width > CHUNK_CHARS:
                pieces.append((begin, i - 1, size))
                size, begin = 0, i
            size += width
        pieces.append((begin, following - 1, size))
    out = []
    for begin, end, size in pieces:
        if out and out[-1][2] + size <= CHUNK_CHARS:
            out[-1] = (out[-1][0], end, out[-1][2] + size)
        else:
            out.append((begin, end, size))
    return [(begin, end) for begin, end, _ in out]


def _section(symbols: list[dict], start: int, end: int) -> str:
    """The objects that start in these lines, else the innermost one around them."""
    inside = [s for s in symbols if start <= s["line_start"] <= end]
    around = [s for s in symbols if s["line_start"] <= start <= s["line_end"]]
    named = inside or sorted(around, key=lambda s: s["line_start"])[-1:]
    return ", ".join(dict.fromkeys(f"{s['kind']} {s['name']}" for s in named))


def _file_line(repo: Path, entry: dict, digest: str, flagged: list[int]) -> dict | None:
    """Chunks of one file as they are stored; None when the file changed since the scan or cannot be read."""
    try:
        data = (repo / entry["path"]).read_bytes()
    except OSError:
        return None
    if hashlib.sha256(data).hexdigest() != digest:
        return None
    text = mask_personal(redact_text(ingest.decode(data), set(flagged))[0])
    lines = [line.rstrip("\r\n") for line in lines_of(text)]
    chunks = [[a, b, _section(entry["symbols"], a, b), "\n".join(line[:MAX_LINE] for line in lines[a - 1:b])]
              for a, b in _cuts(lines, entry["symbols"])]
    return {"path": entry["path"], "chunks": [c for c in chunks if c[3].strip()]}


def build_code(pack: Path) -> int:
    """Write code.jsonl; files whose hash, hidden lines and pack format are unchanged keep their chunks."""
    manifest, cmap = pk.load_manifest(pack), pk.load_json(pack, "codemap.json", {"files": []})
    try:
        repo = pk.repo_root(pack)
    except FileNotFoundError:  # a copy of a pack, or the repository was moved
        return 0
    known = {f["key"]: f for f in _stored(pack)}
    out = []
    for e in cmap["files"]:
        if e["role"] in NO_CONTENT or e["path"] not in manifest["files"]:
            continue
        digest, flagged = manifest["files"][e["path"]], manifest["redactions"].get(e["path"], [])
        key = hashlib.sha256(json.dumps([e["path"], digest, flagged, e.get("parsed", True), manifest["pack_format_version"],
                                         manifest["ragpack_version"]]).encode()).hexdigest()[:16]
        if line := known.get(key) or _file_line(repo, e, digest, flagged):
            out.append({**line, "key": key})
    (pack / CODE_FILE).write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in out), encoding="utf-8",
                                  newline="\n")
    return sum(len(f["chunks"]) for f in out)


def _stored(pack: Path) -> list[dict]:
    p = pack / CODE_FILE
    # Split at "\n" only: code can hold other line separators, which JSON leaves as they are.
    return [json.loads(line) for line in p.read_text(encoding="utf-8").split("\n") if line] if p.is_file() else []


def code_chunks(pack: Path, names: set[str]) -> list[dict]:
    """The stored code as chunks like those of index.load_chunks, each with a first line that says where it is from.
    `names`: the modules of the code map."""
    out = []
    for f in _stored(pack):
        path, module = f["path"], module_of(f["path"], names)
        for start, end, section, text in f["chunks"]:
            head = f"{path}:{start}-{end} (module {module}{'; ' + section if section else ''})"
            out.append({"id": f"code:{path}:{start}-{end}", "doc": "code", "section": section, "text": f"{head}\n{text}",
                        "citations": [f"{path}:{start}-{end}"], "path": path, "module": module})
    return out


# ---------- search ----------

def _load(pack: Path) -> dict:
    cmap = pk.load_json(pack, "codemap.json", {"files": [], "modules": []})
    chunks = code_chunks(pack, module_names(cmap))
    return {**index._postings([index.tokens(c["text"]) for c in chunks]), "chunks": chunks, "cmap": cmap,
            "names": module_names(cmap), "edges": graph.edges(cmap), "importers": graph.importers(cmap),
            "guessed": {(f["path"], t) for f in cmap["files"] for t in f.get("inferred_imports", [])}}


def _code(pack: Path) -> dict:
    stamp = (index._stamp(pack / CODE_FILE), index._stamp(pack / "codemap.json"))
    return index._cached(("code", str(Path(pack).resolve())), stamp, lambda: _load(pack))


def scanned_text(pack: Path, path: str, start: int, end: int) -> str:
    """The stored chunks of a file that touch these lines, as they were at the scan."""
    return "\n".join(text for f in _stored(pack) if f["path"] == path
                     for a, b, _, text in f["chunks"] if a <= end and start <= b)


def _file(cite: str) -> str:
    return parse(cite)[0]


def _wanted(chunk: dict, kind: str | None, module: str | None, names: set[str]) -> bool:
    own = {"code": "code", "codemap": "files"}.get(chunk["doc"], "docs")
    if kind and own != kind:
        return False
    if not module:
        return True
    return any(name == module or name.startswith(module + "/") for name in
               ([chunk["module"]] if own == "code" else {module_of(_file(c), names) for c in chunk["citations"]}))


def _key_words(query: str) -> str:
    """The query without words that every question has; they match comments, not code."""
    words = [w for w in re.findall(r"[^\W_]+|_", unicodedata.normalize("NFC", query)) if w.lower() not in QUESTION_WORDS]
    return " ".join(words) or query


def _fuse(pack: Path, queries: list[str], kind: str | None, module: str | None) -> list[tuple[float, list[dict]]]:
    """Files and sections of documents with their chunks, best first, by reciprocal rank over all queries.

    A file has votes for its card, by keyword and vector, and as many for its code. Without that a file with a telling
    name beats the file that holds the answer."""
    code, docs = _code(pack), index._searcher(pack)
    fused, chunks = defaultdict(float), defaultdict(dict)
    for q in queries:
        words = _key_words(q)
        for source, weight, ranking in ((docs, 1, index._bm25(docs, words)), (docs, 1, index._vector_rank(pack, docs, q)),
                                        (code, CODE_VOTES, index._bm25(code, words))):
            seen = {}
            for i in ranking:
                c = source["chunks"][i]
                if len(seen) == DEPTH:
                    break
                if not _wanted(c, kind, module, code["names"]):
                    continue
                key = c.get("path") or (c["section"] if c["doc"] == "codemap" else c["id"])
                rank = seen.setdefault(key, len(seen) + 1)
                chunks[key].setdefault(c["id"], (c["doc"] != "code", rank, c))
            for key, rank in seen.items():
                fused[key] += weight / (RANK_K + rank)
    order = sorted(fused, key=lambda key: (-fused[key], key))
    return [(fused[key], [c for *_, c in sorted(chunks[key].values(), key=lambda x: x[:2])]) for key in order]


def _top(ranked: list[tuple[float, list[dict]]], k: int) -> list[tuple[float, dict]]:
    """The best chunk of the first k files, with more chunks of the very first; a card only for a file without code."""
    return [(score, c) for place, (score, own) in enumerate(ranked[:k])
            for c in (own[:MAX_PER_FILE] if place < FULL and own[0]["doc"] == "code" else own[:1]) if c["doc"] == own[0]["doc"]]


def _neighbours(pack: Path, ranked: list, top: list) -> list[tuple[float, dict, str]]:
    """The best chunks of files that the first results use or are used by."""
    code, shown = _code(pack), {_file(cite) for _, c in top for cite in c["citations"]}
    beside = {}
    for _, c in top[:NEIGHBOURS]:
        for path in map(_file, c["citations"]):
            for other in [*code["edges"].get(path, []), *code["importers"].get(path, [])]:
                beside.setdefault(other, path)
    out = []
    for score, (c, *_) in ranked:
        path = _file(c["citations"][0]) if c["citations"] else None
        if path in beside and path not in shown:
            shown.add(path)
            out.append((score, c, f"neighbour of {beside[path]}"))
    return out[:NEIGHBOURS]


def _status(pack: Path, chunk: dict, manifest: dict, stale: set[str], seen: dict) -> str:
    if chunk["doc"] != "code":
        return "stale" if chunk["doc"] in stale else chunk.get("status", "current")
    path = chunk["path"]
    if path not in seen:
        try:
            same = ingest.sha256(pk.repo_root(pack) / path) == manifest["files"].get(path)
        except OSError:
            same = False
        seen[path] = "current" if same else "stale"
    return seen[path]


def search(pack: Path, queries: list[str], kind: str | None = None, module: str | None = None, k: int = 10,
           max_tokens: int = 6000) -> list[dict]:
    """Documents, file cards and code for up to four queries, with neighbours from the graph, within a token budget."""
    if kind is not None and kind not in KINDS:
        raise ValueError(f"kind must be one of {', '.join(KINDS)}")
    queries = [q for q in queries if q.strip()][:4]
    ranked = _fuse(pack, queries, kind, module)
    top = _top(ranked, k)
    hits = [(s, c, "match") for s, c in top] + (_neighbours(pack, ranked, top) if kind != "docs" else [])
    manifest, stale, seen = pk.load_manifest(pack), index._state(pack)[0], {}
    return budget_hits([{"chunk_id": c["id"], "text": c["text"], "citations": c["citations"], "score": round(s, 5),
                         "status": _status(pack, c, manifest, stale, seen), "via": via} for s, c, via in hits], max_tokens)


# ---------- who uses what ----------

def _definitions(cmap: dict, name: str) -> list[dict]:
    """Objects and files of this name; the last part decides, and earlier parts have to fit where both have them."""
    wanted, out = sql.parts(name), []
    for f in cmap["files"]:
        if name.lower() in (f["path"].lower(), f["path"].rsplit("/", 1)[-1].lower()):
            out.append({"path": f["path"], "lines": None, "kind": "file", "certain": True})
            continue
        for s in f["symbols"]:
            own = sql.parts(s["name"])
            if wanted and own and own[-1] == wanted[-1] and (len(wanted) < 2 or len(own) < 2 or own[-2] == wanted[-2]):
                out.append({"path": f["path"], "lines": [s["line_start"], s["line_end"]], "kind": s["kind"], "certain": True})
    return sorted(out, key=lambda d: d["kind"] == "table change")  # where it is made comes first


def _mentions(chunks: list[dict], word: str) -> dict[str, int]:
    """{file: first line that holds the word}, from the stored code."""
    pattern, out = re.compile(rf"(?<!\w){re.escape(word)}(?!\w)", re.I), {}
    for c in chunks:
        if c["path"] not in out and (m := pattern.search(c["text"], c["text"].index("\n"))):
            start = int(c["citations"][0].rsplit(":", 1)[1].split("-")[0])
            out[c["path"]] = start + c["text"].count("\n", 0, m.start()) - 1
    return out


def related(pack: Path, name: str) -> dict:
    """Where an object or a file is defined, what it uses and what uses it.

    `certain` is false for a link that was a guess between equal names, and for a file that only holds the word."""
    if not name.strip():
        raise ValueError("name must not be empty")
    code = _code(pack)
    defined = _definitions(code["cmap"], name)
    homes = list(dict.fromkeys(d["path"] for d in defined if d["kind"] != "table change"))
    word = homes[0].rsplit("/", 1)[-1].rsplit(".", 1)[0] if homes and defined[0]["kind"] == "file" else (
        sql.parts(name) or [name])[-1]
    lines = _mentions(code["chunks"], word)
    linked = {user: any((user, home) not in code["guessed"] for home in homes if home in code["edges"].get(user, []))
              for home in homes for user in code["importers"].get(home, [])}
    if not all(d["kind"] == "file" for d in defined):  # a file uses this object only if it names it
        linked = {p: c for p, c in linked.items() if p in lines}
    users = [*sorted(linked, key=lambda p: (not linked[p], p)), *sorted(lines.keys() - linked.keys() - set(homes))]
    uses = [(t, (home, t) not in code["guessed"]) for home in homes for t in code["edges"].get(home, [])]
    first = lambda p: [lines[p], lines[p]] if p in lines else None  # noqa: E731
    out = {"name": name, "defined_in": defined, "uses": [{"path": p, "lines": None, "certain": c} for p, c in dict(uses).items()],
           "used_by": [{"path": p, "lines": first(p), "certain": linked.get(p, False)} for p in users]}
    left = {key: len(out[key]) - MAX_ITEMS for key in ("defined_in", "uses", "used_by") if len(out[key]) > MAX_ITEMS}
    return {**out, **{key: out[key][:MAX_ITEMS] for key in left}, **({"left_out": left} if left else {})}
