"""Pack quality benchmark: fixed sample repositories, reference documents and questions (feature 006).

Run from a checkout: uv run python -m ragpack.bench [--out report.json]. Offline; no model call.
Keyword-only search is measured by deleting the temporary pack's vectors.npy, the path index.query
takes when the embedding model is missing, so retrieval itself runs unchanged in both modes.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

from ragpack import index, profiles
from ragpack import pack as pk

BENCH_DIR = Path(__file__).resolve().parents[2] / "bench"
K = 5
DEPTH = 10  # hits fetched per question; MRR counts the first match within these
PROFILE = "bench"
GENERATED_DOCS = {"tree", "security"}  # written by the scan, not by an agent
GIT_IDENTITY = {"GIT_AUTHOR_NAME": "bench", "GIT_AUTHOR_EMAIL": "bench@example.invalid",
                "GIT_COMMITTER_NAME": "bench", "GIT_COMMITTER_EMAIL": "bench@example.invalid",
                "GIT_AUTHOR_DATE": "2026-01-01T00:00:00+00:00", "GIT_COMMITTER_DATE": "2026-01-01T00:00:00+00:00"}
CODE_SPAN = re.compile(r"`([^`\n]+)`")
FENCED = re.compile(r"```.*?```", re.S)
ENTITY = re.compile(r"^[A-Za-z_][\w./-]*$")


# ---------- retrieval metrics ----------

def _files(hit: dict) -> set[str]:
    return {c.split(":")[0] for c in hit["citations"]}


def recall_at(hits: list[dict], evidence: list[str], k: int) -> float:
    """Share of the evidence files cited by the top-k hits."""
    cited = set().union(*(_files(h) for h in hits[:k]))
    return len(cited & set(evidence)) / len(evidence)


def reciprocal_rank(hits: list[dict], evidence: list[str]) -> float:
    return next((1 / rank for rank, h in enumerate(hits, 1) if _files(h) & set(evidence)), 0.0)


def supported(hits: list[dict], terms: list[str], k: int = K) -> bool:
    """Deterministic judge: every answer term occurs in the top-k text."""
    text = " ".join(h["text"] for h in hits[:k]).lower()
    return all(t.lower() in text for t in terms)


def score_question(hits: list[dict], item: dict) -> dict:
    evidence = item["evidence"]
    match = recall_at(hits, evidence, K) > 0
    return {"recall@1": recall_at(hits, evidence, 1), "recall@3": recall_at(hits, evidence, 3),
            "recall@5": recall_at(hits, evidence, 5), "mrr": reciprocal_rank(hits, evidence),
            "citation_match": float(match), "score": float(match and supported(hits, item["answer"]))}


def aggregate(rows: list[dict]) -> dict:
    """Macro mean over questions, rounded to 3 decimals."""
    return {key: round(sum(r[key] for r in rows) / len(rows), 3) for key in rows[0]} | {"questions": len(rows)}


# ---------- existence ratio ----------

def entities(body: str) -> list[str]:
    """Code names in inline code spans: identifiers and paths; not commands, flags or ALL-CAPS constants."""
    names = [s.strip().removesuffix("()") for s in CODE_SPAN.findall(FENCED.sub("", body))]
    return [n for n in names if ENTITY.match(n) and not n.isupper()]


def known_names(cmap: dict) -> set[str]:
    names = {m["name"] for m in cmap["modules"]}
    for f in cmap["files"]:
        parts = f["path"].split("/")
        names |= {f["path"], *parts, parts[-1].rsplit(".", 1)[0]} | {s["name"] for s in f["symbols"]}
    return names


def _exists(name: str, known: set[str]) -> bool:
    return name in known or name.rsplit(".", 1)[-1] in known  # Ledger.load -> load


def existence_ratio(pack: Path) -> dict:
    """Entities named in written documents that exist in the code map, with the missing names."""
    known = known_names(pk.load_json(pack, "codemap.json", {"modules": [], "files": []}))
    found: list[str] = []
    for d in pk.load_manifest(pack)["documents"]:
        p = pk.doc_path(pack, d["id"])
        if d["id"] not in GENERATED_DOCS and d["status"] != "pending" and p.is_file():
            found += entities(pk.read_document(p)[1])
    existing = sum(_exists(e, known) for e in found)
    return {"ratio": round(existing / len(found), 3) if found else None, "entities": len(found),
            "existing": existing, "missing": sorted({e for e in found if not _exists(e, known)})}


# ---------- running the benchmark ----------

@contextmanager
def _environ(**values: str):
    old = {k: os.environ.get(k) for k in values}
    os.environ.update(values)
    try:
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def _git_repo(src: Path, dest: Path) -> None:
    """Copy a sample and commit it with a fixed identity and date, so the revision is stable."""
    shutil.copytree(src, dest)
    env = {**os.environ, **GIT_IDENTITY}
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "bench sample"]):
        subprocess.run(["git", "-C", str(dest), *args], check=True, capture_output=True, env=env)


def prepare(name: str, bench_dir: Path, work: Path) -> tuple[Path, dict]:
    """Scan a sample without scanners, write its reference documents, build the index."""
    profiles.PROFILES.setdefault(PROFILE, {**profiles.PROFILES["quick"], "checks": []})
    case = json.loads((bench_dir / "cases" / f"{name}.json").read_text(encoding="utf-8"))
    repo, pack = work / name, work / f"{name}-pack"
    _git_repo(bench_dir / "repos" / name, repo)
    pk.scan(repo, PROFILE, out=pack)
    for doc in case["docs"]:
        result = pk.write_doc(pack, doc["id"], doc["title"], doc["body"], writer={"kind": "bench"})
        if not result["ok"]:
            raise ValueError(f"{name}: document {doc['id']} rejected: {result['citation_errors']}")
    scanned = set(pk.load_manifest(pack)["files"])
    for q in case["questions"]:
        if not set(q["evidence"]) <= scanned:
            raise ValueError(f"{name}: evidence not scanned for question {q['question']!r}")
    index.build(pack)
    return pack, case


def _run_mode(pack: Path, questions: list[dict]) -> list[dict]:
    return [score_question(index.query(pack, q["question"], DEPTH), q) for q in questions]


def measure(pack: Path, questions: list[dict]) -> dict:
    """Per-question rows for hybrid (when vectors exist) and bm25."""
    vectors = pack / "vectors.npy"
    hybrid = _run_mode(pack, questions) if vectors.is_file() else {"skipped": "embedding model not installed"}
    vectors.unlink(missing_ok=True)
    return {"bm25": _run_mode(pack, questions), "hybrid": hybrid}


def _summary(modes: dict) -> dict:
    return {m: aggregate(rows) if isinstance(rows, list) else rows for m, rows in modes.items()}


def run(bench_dir: Path = BENCH_DIR) -> dict:
    names = sorted(p.stem for p in (bench_dir / "cases").glob("*.json"))
    if not names:
        raise FileNotFoundError("no benchmark cases found; run from a ragpack checkout or pass --bench-dir")
    repos, measured, symbols = {}, [], 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp, _environ(RAGPACK_HOME=str(Path(tmp) / "home")):
        for name in names:
            pack, case = prepare(name, bench_dir, Path(tmp))
            symbols += sum(len(f["symbols"]) for f in pk.load_json(pack, "codemap.json")["files"])
            existence = existence_ratio(pack)
            modes = measure(pack, case["questions"])
            repos[name] = _summary(modes) | {"existence": existence}
            measured.append(modes)
    overall = _summary(_pooled(measured)) | {"existence": _overall_existence(repos)}
    return {"environment": _environment(repos, symbols, overall["bm25"]["questions"]), "repos": repos,
            "overall": overall}


def _pooled(measured: list[dict]) -> dict:
    """All questions of all samples; hybrid stays skipped if any sample skipped it."""
    skipped = next((m["hybrid"] for m in measured if isinstance(m["hybrid"], dict)), None)
    return {"bm25": [row for m in measured for row in m["bm25"]],
            "hybrid": skipped or [row for m in measured for row in m["hybrid"]]}


def _environment(repos: dict, symbols: int, questions: int) -> dict:
    vectors = all(isinstance(r["hybrid"], dict) and "skipped" not in r["hybrid"] for r in repos.values())
    return {"vector_search": vectors, "embedding_model": index.EMBED_MODEL if vectors else None,
            "symbols": symbols, "questions": questions, "k": K, "profile": PROFILE}


def _overall_existence(repos: dict) -> dict:
    total = sum(r["existence"]["entities"] for r in repos.values())
    existing = sum(r["existence"]["existing"] for r in repos.values())
    missing = sorted({m for r in repos.values() for m in r["existence"]["missing"]})
    return {"ratio": round(existing / total, 3) if total else None, "entities": total, "existing": existing,
            "missing": missing}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m ragpack.bench", description="Offline pack quality benchmark.")
    parser.add_argument("--bench-dir", type=Path, default=BENCH_DIR, help="folder with repos/ and cases/")
    parser.add_argument("--out", type=Path, help="write the JSON report here instead of printing it")
    args = parser.parse_args(argv)
    try:
        report = run(args.bench_dir)
    except (FileNotFoundError, ValueError) as e:
        parser.exit(2, f"error: {e}\n")
    text = json.dumps(report, indent=1) + "\n"
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
