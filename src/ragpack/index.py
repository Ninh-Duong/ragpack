"""Chunks, embeddings, hybrid (BM25 + vector) search, and llms.txt files."""

import json
import math
import re
from collections import Counter
from pathlib import Path

from ragpack import jsonio
from ragpack.pack import CITATION, doc_path, line_counts, load_json, load_manifest, read_document
from ragpack.paths import assets_dir

EMBED_MODEL = "BAAI/bge-small-en-v1.5"
RRF_K = 60
_model_cache: dict = {}


def _stem(word: str) -> str:
    # ponytail: crude suffix strip so "redacted" matches "redact"; swap for a real stemmer if recall suffers
    for suffix in ("ing", "ed", "es", "s"):
        if len(word) > len(suffix) + 3 and word.endswith(suffix):
            return word[: -len(suffix)]
    return word


def tokens(text: str) -> list[str]:
    words = re.findall(r"[A-Za-z0-9]+", re.sub(r"([a-z])([A-Z])", r"\1 \2", text))
    return [_stem(w.lower()) for w in words]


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
            if not part.strip():
                continue
            heading = part.splitlines()[0].lstrip("# ").strip()
            cites = sorted({m.group(0)[1:-1] for m in CITATION.finditer(part) if m.group(1) in counts})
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


def embed(texts: list[str]):
    """Embeddings as a numpy array, or None when the bundled model is not installed."""
    models = assets_dir() / "models"
    if not models.is_dir():
        return None
    try:
        if "model" not in _model_cache:
            from fastembed import TextEmbedding
            _model_cache["model"] = TextEmbedding(EMBED_MODEL, cache_dir=str(models), local_files_only=True)
        import numpy as np
        return np.array(list(_model_cache["model"].embed(texts)), dtype="float32")
    except Exception:
        return None


def build(pack: Path) -> dict:
    chunks = doc_chunks(pack, line_counts(pack)) + file_chunks(pack)
    from ragpack import tokens
    for c in chunks:
        c["tokens"] = tokens.count(c["text"])  # format 1.2
    with (pack / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for c in chunks:
            f.write(json.dumps(c) + "\n")
    vectors = embed([c["text"] for c in chunks]) if chunks else None
    if vectors is not None:
        import numpy as np
        np.save(pack / "vectors.npy", vectors)
    else:
        (pack / "vectors.npy").unlink(missing_ok=True)

    def record_index(manifest: dict) -> dict:
        manifest["skipped_checks"] = [s for s in manifest["skipped_checks"] if s["check"] != "vector-search"]
        manifest["embedding_model"] = EMBED_MODEL if vectors is not None else None
        manifest["tokenizer"] = tokens.method()
        if vectors is None:
            manifest["skipped_checks"].append({"check": "vector-search", "reason": "embedding model not installed"})
        return manifest

    jsonio.update_json(pack / "manifest.json", record_index)
    write_llms(pack)
    return {"chunks": len(chunks), "vector_search": vectors is not None}


def load_chunks(pack: Path) -> list[dict]:
    p = pack / "chunks.jsonl"
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines()] if p.is_file() else []


def bm25_rank(question: str, docs: list[list[str]], k1: float = 1.5, b: float = 0.75) -> list[int]:
    n = len(docs)
    avg = sum(map(len, docs)) / max(n, 1)
    df = Counter(t for d in docs for t in set(d))
    q = set(tokens(question))
    scores = []
    for i, d in enumerate(docs):
        tf = Counter(d)
        s = sum(math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) * tf[t] * (k1 + 1)
                / (tf[t] + k1 * (1 - b + b * len(d) / avg)) for t in q if t in tf)
        scores.append((s, i))
    return [i for s, i in sorted(scores, reverse=True) if s > 0]


def vector_rank(pack: Path, question: str) -> list[int]:
    p = pack / "vectors.npy"
    if not p.is_file():
        return []
    q = embed([question])
    if q is None:
        return []
    import numpy as np
    m = np.load(p)
    sims = m @ q[0] / (np.linalg.norm(m, axis=1) * np.linalg.norm(q[0]) + 1e-9)
    return [int(i) for i in np.argsort(-sims)]


def query(pack: Path, question: str, k: int = 5) -> list[dict]:
    chunks = load_chunks(pack)
    fused: dict[int, float] = {}
    for ranking in (bm25_rank(question, [tokens(c["text"] + " " + " ".join(c["symbols"])) for c in chunks]),
                    vector_rank(pack, question)):
        for rank, i in enumerate(ranking[:100]):
            fused[i] = fused.get(i, 0) + 1 / (RRF_K + rank + 1)
    top = sorted(fused, key=fused.get, reverse=True)[:k]
    # The manifest is the truth: a rescan can mark documents stale without rebuilding the index.
    stale = {d["id"] for d in (load_json(pack, "manifest.json") or {}).get("documents", []) if d["status"] == "stale"}
    return [{"chunk_id": chunks[i]["id"], "text": chunks[i]["text"], "citations": chunks[i]["citations"],
             "score": round(fused[i], 5),
             "status": "stale" if chunks[i]["doc"] in stale else chunks[i].get("status", "current")}
            for i in top]


def write_llms(pack: Path) -> None:
    manifest = load_manifest(pack)
    docs = [(d["id"], *read_document(doc_path(pack, d["id"]))) for d in manifest["documents"]
            if d["status"] != "pending" and doc_path(pack, d["id"]).is_file()]
    overview = next((body for doc_id, _, body in docs if doc_id == "overview"), "")
    paras = [p for p in overview.split("\n\n") if p.strip() and not p.lstrip().startswith("#")]
    summary = paras[0] if paras else "Knowledge pack generated by ragpack; the overview is not written yet."
    from ragpack import tokens
    full = "\n\n---\n\n".join(body.strip() for _, _, body in docs) + "\n"
    lines = [f"# {manifest['repo']['name']}", "", f"> {summary.strip()}", "",
             f"All documents in one file: [llms-full.txt](llms-full.txt), {tokens.count(full)} tokens.", "", "## Docs", ""]
    lines += [f"- [{meta.get('title', doc_id)}](docs/{doc_id}.md): {meta.get('tokens') or tokens.count(body.strip())} tokens"
              for doc_id, meta, body in docs]
    (pack / "llms.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (pack / "llms-full.txt").write_text(full, encoding="utf-8")
