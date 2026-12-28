"""Chunks, embeddings, hybrid (BM25 + vector) search, and llms.txt files."""

import contextlib
import hashlib
import json
import math
import re
import threading
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from ragpack import jsonio
from ragpack.pack import (
    CITATION,
    INFERRED,
    SCAN_DOCS,
    doc_path,
    line_counts,
    load_json,
    load_manifest,
    read_document,
    without_diagrams,
)
from ragpack.paths import assets_dir

EMBED_MODEL = "BAAI/bge-small-en-v1.5"  # the name fastembed knows
EMBED_ID = "BAAI/bge-small-en-v1.5-int8"  # in the manifest: vectors of another copy of the model are never mixed in
MODEL_FOLDER = "bge-small-en-v1.5-int8"  # in assets/models, made by scripts/fetch_assets.py
RRF_K = 60
BATCH = 256  # texts per embedding call; the deadline is checked between batches
MAX_CACHED = 8  # packs whose query index stays in memory
_model_cache: dict = {}
_cache: dict = {}
_cache_lock = threading.Lock()


def _stem(word: str) -> str:
    # ponytail: crude suffix strip so "redacted" matches "redact"; swap for a real stemmer if recall suffers
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def _without_accents(word: str) -> str:
    plain = unicodedata.normalize("NFD", word.replace("đ", "d"))
    return "".join(c for c in plain if not unicodedata.combining(c))


def tokens(text: str) -> list[str]:
    """Words in lower case, camelCase and snake_case split; a word with accents also without them."""
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    if text.isascii():
        return [_stem(w) for w in re.findall(r"[a-z0-9]+", text.lower())]
    out = []
    for word in re.findall(r"[^\W_]+", unicodedata.normalize("NFC", text).lower()):
        out.append(_stem(word))
        if not word.isascii() and (plain := _without_accents(word)) != word:
            out.append(plain)
    return out


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "intro"


def doc_chunks(pack: Path, counts: dict[str, int]) -> list[dict]:
    manifest = load_manifest(pack)
    out = []
    for d in manifest["documents"]:
        p = doc_path(pack, d["id"])
        if d["status"] == "pending" or not p.is_file():
            continue
        _, body = read_document(p)
        status = "stale" if d["status"] == "stale" else "current"
        for part in re.split(r"(?m)^(?=## )", body):
            if not re.sub(r"(?m)^#.*$", "", part).strip():  # empty, or only a heading
                continue
            heading = part.splitlines()[0].lstrip("# ").strip()
            cites = sorted({m.group(0)[1:-1] for m in CITATION.finditer(without_diagrams(part)) if m.group(1) in counts})
            out.append({"id": f"{d['id']}#{_slug(heading)}", "doc": d["id"], "section": heading,
                        "text": part.strip(), "citations": cites, "symbols": [],
                        "language": manifest.get("language", "en"),
                        "status": status})
    return out


def file_chunks(pack: Path) -> list[dict]:
    out = []
    for f in load_json(pack, "codemap.json", {"files": []})["files"]:
        syms = [f"{s['kind']} {s['name']} (lines {s['line_start']}-{s['line_end']})" for s in f["symbols"]]
        text = (f"File {f['path']}: {f['language'] or 'text'}, {f['role']}, {f['lines']} lines"
                + (", entry point" if f["entry_point"] else "")
                + (f". {f['summary']}" if f.get("summary") else "")
                + (". Symbols: " + "; ".join(syms) if syms else "."))
        out.append({"id": f"file:{f['path']}", "doc": "codemap", "section": f["path"], "text": text,
                    "citations": [f["path"]], "symbols": [s["name"] for s in f["symbols"]], "language": "en",
                    "status": "current"})
    return out


def _model_dir() -> Path:
    return assets_dir() / "models" / MODEL_FOLDER


def embed(texts: list[str]):
    """Embeddings as a numpy array, or None when the bundled model is not installed."""
    folder = _model_dir()
    if not folder.is_dir():
        return None
    try:
        if "model" not in _model_cache:
            from fastembed import TextEmbedding
            _model_cache["model"] = TextEmbedding(EMBED_MODEL, specific_model_path=str(folder), cache_dir=str(folder.parent),
                                                  local_files_only=True)
        import numpy as np
        return np.array(list(_model_cache["model"].embed(texts)), dtype="float32")
    except Exception:
        return None


def _model_available() -> bool:
    return "model" in _model_cache or _model_dir().is_dir()


def preload() -> None:
    """Import the embedding library on another thread: it takes over a second, which a scan spends on gitleaks anyway."""
    def load() -> None:
        with contextlib.suppress(Exception):  # embed() meets the same error and handles it
            import fastembed  # noqa: F401
    if _model_available():
        threading.Thread(target=load, daemon=True).start()


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _previous_vectors(pack: Path) -> dict:
    """{sha256 of chunk text: vector} from the index on disk, when it used this model and is aligned.
    A zero row is a chunk that got no vector before the time budget ended."""
    p = pack / "vectors.npy"
    if (load_json(pack, "manifest.json") or {}).get("embedding_model") != EMBED_ID or not p.is_file():
        return {}
    import numpy as np
    old = load_chunks(pack)
    try:
        m = np.load(p)
    except (OSError, ValueError):
        return {}
    return {_sha(c["text"]): m[i] for i, c in enumerate(old) if m[i].any()} if len(m) == len(old) else {}


def _vectors(texts: list[str], previous: dict, deadline: float | None, on_vectors=None) -> tuple:
    """Return (vectors or None, chunks embedded, chunks reused, reason when vector search is skipped or incomplete).
    At the deadline the finished vectors are returned, with zero rows for the chunks that have none yet."""
    keys = [_sha(t) for t in texts]
    todo = list(dict.fromkeys(k for k in keys if k not in previous))
    if not texts or (not todo and not _model_available()):
        return None, 0, 0, "embedding model not installed"
    by_key, new, reason = dict(zip(keys, texts, strict=True)), {}, None
    for i in range(0, len(todo), BATCH):
        if deadline is not None and time.monotonic() > deadline:
            reason = "profile time budget exceeded"
            break
        if on_vectors:
            on_vectors(i, len(todo))
        batch = todo[i:i + BATCH]
        v = embed([by_key[k] for k in batch])
        if v is None:
            return None, 0, 0, "embedding model not installed"
        new.update(zip(batch, v, strict=True))
    done = {**previous, **new}
    size = next((len(done[k]) for k in keys if k in done), None)
    if size is None:
        return None, 0, 0, reason
    import numpy as np
    vectors = np.zeros((len(keys), size), dtype="float32")
    for i, k in enumerate(keys):
        if k in done:
            vectors[i] = done[k]
    return vectors, len(new), sum(k in previous for k in keys), reason


def build(pack: Path, deadline: float | None = None, on_vectors=None) -> dict:
    """Write chunks, vectors, code chunks and llms files. Vectors of unchanged chunk text are reused from the previous index;
    new text is embedded in batches until `deadline` (time.monotonic) passes; on_vectors(done, total) counts them."""
    chunks = doc_chunks(pack, line_counts(pack)) + file_chunks(pack)
    from ragpack import tokens
    for c in chunks:
        c["tokens"] = tokens.count(c["text"])  # format 1.2
    previous = _previous_vectors(pack)  # read before the files are replaced
    vectors, embedded, reused, reason = _vectors([c["text"] for c in chunks], previous, deadline, on_vectors)
    with (pack / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c) + "\n")
    if vectors is not None:
        import numpy as np
        np.save(pack / "vectors.npy", vectors)
    else:
        (pack / "vectors.npy").unlink(missing_ok=True)

    def record_index(manifest: dict) -> dict:
        manifest["skipped_checks"] = [s for s in manifest["skipped_checks"] if s["check"] != "vector-search"]
        manifest["embedding_model"] = EMBED_ID if vectors is not None else None
        manifest["tokenizer"] = tokens.method()
        manifest.setdefault("incremental", {}).update(chunks_embedded=embedded, chunks_reused=reused)
        if reason:
            manifest["skipped_checks"].append({"check": "vector-search", "reason": reason})
        return manifest

    jsonio.update_json(pack / "manifest.json", record_index)
    write_llms(pack)
    from ragpack import search
    search.build_code(pack)
    return {"chunks": len(chunks), "vector_search": vectors is not None, "embedded": embedded, "reused": reused}


def load_chunks(pack: Path) -> list[dict]:
    p = pack / "chunks.jsonl"
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()] if p.is_file() else []


# ---------- query (cached per pack for the long-running MCP server) ----------

def _stamp(p: Path):
    try:
        st = p.stat()
        return st.st_mtime_ns, st.st_size
    except FileNotFoundError:
        return None


def _cached(key: tuple, stamp, load):
    """Value of `key` while `stamp` is unchanged; `load()` builds it otherwise. Oldest entries are dropped first."""
    with _cache_lock:
        hit = _cache.get(key)
    if hit and hit[0] == stamp:
        return hit[1]
    value = load()
    with _cache_lock:
        while len(_cache) >= 2 * MAX_CACHED:  # two entries per pack: index and manifest state
            _cache.pop(next(iter(_cache)))
        _cache[key] = (stamp, value)
    return value


def _postings(docs: list[list[str]]) -> dict:
    postings = defaultdict(list)
    for i, d in enumerate(docs):
        for t, tf in Counter(d).items():
            postings[t].append((i, tf))
    lengths = [len(d) for d in docs]
    return {"postings": dict(postings), "lengths": lengths, "avg": sum(lengths) / max(len(docs), 1)}


def _bm25(stats: dict, question: str, k1: float = 1.5, b: float = 0.75) -> list[int]:
    """BM25 over the postings of the question's terms only; ties ordered by chunk index, highest first."""
    lengths, avg, n = stats["lengths"], stats["avg"], len(stats["lengths"])
    scores: dict[int, float] = {}
    for t in set(tokens(question)):
        posting = stats["postings"].get(t, ())
        idf = math.log(1 + (n - len(posting) + 0.5) / (len(posting) + 0.5))
        for i, tf in posting:
            scores[i] = scores.get(i, 0) + idf * tf * (k1 + 1) / (tf + k1 * (1 - b + b * lengths[i] / avg))
    return [i for i, s in sorted(scores.items(), key=lambda x: (x[1], x[0]), reverse=True) if s > 0]


def bm25_rank(question: str, docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[int]:
    return _bm25(_postings(docs), question, k1, b)


def _load_searcher(pack: Path) -> dict:
    chunks = load_chunks(pack)
    stats = _postings([tokens(c["text"] + " " + " ".join(c["symbols"])) for c in chunks])
    unit, p = None, pack / "vectors.npy"
    if p.is_file():
        import numpy as np
        m = np.load(p)
        if len(m) == len(chunks):
            unit = m / (np.linalg.norm(m, axis=1, keepdims=True) + 1e-9)
    return {**stats, "chunks": chunks, "unit": unit}


def _searcher(pack: Path) -> dict:
    stamp = (_stamp(pack / "chunks.jsonl"), _stamp(pack / "vectors.npy"))
    return _cached(("index", str(Path(pack).resolve())), stamp, lambda: _load_searcher(pack))


def _state(pack: Path) -> tuple[set[str], bool]:
    """(ids of stale documents, whether the vectors come from the bundled model)."""
    # The manifest is the truth: a rescan can mark documents stale without rebuilding the index.
    def load() -> tuple[set[str], bool]:
        manifest = load_json(pack, "manifest.json") or {}
        return ({d["id"] for d in manifest.get("documents", []) if d["status"] == "stale"},
                manifest.get("embedding_model") == EMBED_ID)
    return _cached(("state", str(Path(pack).resolve())), _stamp(pack / "manifest.json"), load)


def _vector_rank(pack: Path, searcher: dict, question: str) -> list[int]:
    if searcher["unit"] is None or not _state(pack)[1]:
        return []
    q = embed([question])
    if q is None:
        return []
    import numpy as np
    sims = searcher["unit"] @ (q[0] / (np.linalg.norm(q[0]) + 1e-9))
    order = np.argsort(-sims)
    return [int(i) for i in order[searcher["unit"][order].any(axis=1)][:100]]  # a zero row has no vector yet


def vector_rank(pack: Path, question: str) -> list[int]:
    return _vector_rank(pack, _searcher(pack), question)


def query(pack: Path, question: str, k: int = 5) -> list[dict]:
    searcher = _searcher(pack)
    chunks = searcher["chunks"]
    fused: dict[int, float] = {}
    for ranking in (_bm25(searcher, question), _vector_rank(pack, searcher, question)):
        for rank, i in enumerate(ranking[:100]):
            fused[i] = fused.get(i, 0) + 1 / (RRF_K + rank + 1)
    top = sorted(fused, key=fused.get, reverse=True)[:k]
    stale = _state(pack)[0]
    return [{"chunk_id": chunks[i]["id"], "text": chunks[i]["text"], "citations": chunks[i]["citations"],
             "score": round(fused[i], 5),
             "status": "stale" if chunks[i]["doc"] in stale else chunks[i].get("status", "current")}
            for i in top]


def _description(body: str) -> str:
    """First sentence of the first paragraph of plain text, without citations and links; "" when there is none."""
    text = re.sub(r"(?ms)^[ \t]*```.*?(?:^[ \t]*```|\Z)|^#[^\n]*$", "\n", body)
    prose = (p for p in re.split(r"\n\s*\n", text) if p.strip() and not re.match(r"\s*([-*+]\s|[>|<]|\d+[.)]\s)", p))
    text = CITATION.sub("", next(prose, "").replace(INFERRED, ""))
    text = " ".join(re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text).split())
    text = re.sub(r"\s+([.,;:])", r"\1", text)
    return re.split(r"(?<=[.!?])\s+(?=[^\sa-z])", text, maxsplit=1)[0][:300]


def write_llms(pack: Path) -> None:
    manifest = load_manifest(pack)
    docs = [(d["id"], *read_document(doc_path(pack, d["id"]))) for d in manifest["documents"]
            if d["status"] != "pending" and doc_path(pack, d["id"]).is_file()]
    overview = next((body for doc_id, _, body in docs if doc_id == "overview"), "")
    paras = [p for p in overview.split("\n\n") if p.strip() and not p.lstrip().startswith("#")]
    summary = paras[0] if paras else "Knowledge pack generated by ragpack; the overview is not written yet."
    from ragpack import tokens
    full = "\n\n---\n\n".join(body.strip() for doc_id, _, body in docs if doc_id not in SCAN_DOCS) + "\n"
    lines = [f"# {manifest['repo']['name']}", "", f"> {summary.strip()}", "",
             f"The written documents in one file: [llms-full.txt](llms-full.txt), {tokens.count(full)} tokens.", "",
             "## Docs", ""]
    for doc_id, meta, body in docs:
        about = _description(body)
        lines.append(f"- [{meta.get('title', doc_id)}](docs/{doc_id}.md): {meta.get('tokens') or tokens.count(body.strip())} "
                     f"tokens{'. ' + about if about else ''}")
    (pack / "llms.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (pack / "llms-full.txt").write_text(full, encoding="utf-8")
