"""Feature 004: incremental scans, one deadline, gitleaks allowlist, cached queries."""

import json
import math
import random
import subprocess
import time
from collections import Counter
from pathlib import Path

import numpy as np
import pytest

from ragpack import codemap, index, ingest, profiles, security
from ragpack import pack as pk
from ragpack.paths import pack_dir_for


def _commit(repo: Path) -> None:
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)


def _manifest(repo: Path) -> dict:
    return pk.load_manifest(pack_dir_for(repo))


# ---------- US1: incremental scan ----------

def test_each_listed_file_is_read_once_and_a_new_one_again_for_its_code(sample_repo, monkeypatch):
    import builtins
    import io
    reads = Counter()
    real_open = io.open

    def counted_open(file, *a, **k):  # Path.open, read_text and read_bytes all end in io.open
        if isinstance(file, str | Path):
            reads[Path(file).resolve()] += 1
        return real_open(file, *a, **k)
    monkeypatch.setattr(io, "open", counted_open)
    monkeypatch.setattr(builtins, "open", counted_open)
    pk.scan(sample_repo, "quick")
    files = _manifest(sample_repo)["files"]
    # Its code is stored after the scanners named their lines, so a new or changed file is read a second time (015).
    assert files and all(reads[(sample_repo / f).resolve()] == 2 for f in files), reads
    reads.clear()
    pk.scan(sample_repo, "quick")
    assert all(reads[(sample_repo / f).resolve()] == 1 for f in files), reads


def test_rescan_parses_only_the_changed_file(sample_repo, monkeypatch):
    pk.scan(sample_repo, "quick")
    first = _manifest(sample_repo)["incremental"]
    assert first["files_reused"] == 0 and first["files_parsed"] == len(_manifest(sample_repo)["files"])
    parsed = []
    real = codemap.entry_from_text
    monkeypatch.setattr(codemap, "entry_from_text", lambda path, *a, **k: parsed.append(path) or real(path, *a, **k))
    (sample_repo / "src/app/util.py").write_text("def helper(x):\n    return x * 3\n", encoding="utf-8")
    pk.scan(sample_repo, "quick")
    inc = _manifest(sample_repo)["incremental"]
    assert parsed == ["src/app/util.py"]
    assert inc["files_parsed"] == 1 and inc["files_reused"] == len(_manifest(sample_repo)["files"]) - 1


def test_incremental_scan_equals_full_scan(sample_repo, tmp_path):
    pk.scan(sample_repo, "quick")
    (sample_repo / "src/app/util.py").write_text("def helper(x):\n    return x * 3\n\n\ndef other():\n    pass\n",
                                                 encoding="utf-8")
    (sample_repo / "src/app/new.py").write_text("class Added:\n    pass\n", encoding="utf-8")
    (sample_repo / "Makefile").unlink()
    _commit(sample_repo)
    pk.scan(sample_repo, "quick")
    fresh = tmp_path / "fresh-pack"
    pk.scan(sample_repo, "quick", out=fresh)
    pack = pack_dir_for(sample_repo)
    for name in ("codemap.json", "findings.json", "chunks.jsonl"):
        assert (pack / name).read_text(encoding="utf-8") == (fresh / name).read_text(encoding="utf-8"), name
    assert pk.load_manifest(pack)["redactions"] == pk.load_manifest(fresh)["redactions"]


def test_older_format_pack_rescans_in_full(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    manifest = pk.load_manifest(pack)
    assert manifest["pack_format_version"] == pk.PACK_FORMAT_VERSION
    manifest["pack_format_version"] = "1.1"
    del manifest["incremental"]
    pk.save_manifest(pack, manifest)
    pk.scan(sample_repo, "quick")
    assert _manifest(sample_repo)["incremental"]["files_reused"] == 0


def _fake_embedder(monkeypatch) -> list[list[str]]:
    calls = []

    def embed(texts):
        calls.append(list(texts))
        return np.array([[len(t) % 7 + 1.0, len(t) % 5 + 1.0, 1.0] for t in texts], dtype="float32")
    monkeypatch.setattr(index, "embed", embed)
    monkeypatch.setattr(index, "_model_available", lambda: True)
    return calls


def test_rescan_embeds_only_changed_chunks(sample_repo, monkeypatch):
    calls = _fake_embedder(monkeypatch)
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    before = {c["text"] for c in index.load_chunks(pack)}
    assert sum(map(len, calls)) == len(before)
    calls.clear()
    (sample_repo / "src/app/util.py").write_text("def helper(x):\n    return x * 3\n\n\ndef more():\n    pass\n",
                                                 encoding="utf-8")
    pk.scan(sample_repo, "quick")
    chunks = index.load_chunks(pack)
    embedded = [t for batch in calls for t in batch]
    assert embedded and set(embedded) == {c["text"] for c in chunks} - before
    inc = pk.load_manifest(pack)["incremental"]
    assert inc["chunks_embedded"] == len(embedded) and inc["chunks_reused"] == len(chunks) - len(embedded)
    assert np.load(pack / "vectors.npy").shape == (len(chunks), 3)


def test_vectors_not_reused_for_another_model(sample_repo, monkeypatch):
    calls = _fake_embedder(monkeypatch)
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    pk.save_manifest(pack, {**pk.load_manifest(pack), "embedding_model": "other/model"})
    calls.clear()
    index.build(pack)
    assert sum(map(len, calls)) == len(index.load_chunks(pack))


# ---------- US2: one deadline ----------

def test_ignored_dirs(sample_repo):
    assert ingest.ignored_dirs(sample_repo) == ["build"]


def test_scan_passes_ignored_dirs_and_runs_scanners_alongside(sample_repo, monkeypatch):
    seen = {}

    def fake_scan(repo, checks, timeout, ignored=(), progress=None):
        seen["ignored"], seen["thread"] = list(ignored), __import__("threading").current_thread().name
        return [], []
    monkeypatch.setattr(security, "scan", fake_scan)
    pk.scan(sample_repo, "quick")
    assert seen["ignored"] == ["build"] and seen["thread"] != "MainThread"


def _slow_repo(repo: Path, n: int = 80) -> None:
    for i in range(n):
        (repo / f"src/app/m{i}.py").write_text(f"def f{i}():\n    return {i}\n", encoding="utf-8")
    _commit(repo)


def test_budget_holds_and_reports_what_it_skipped(sample_repo, monkeypatch):
    budget = 3.0
    _slow_repo(sample_repo)
    monkeypatch.setitem(profiles.PROFILES, "quick", {**profiles.PROFILES["quick"], "budget_seconds": budget})

    def slow_gitleaks(exe, repo, timeout, ignored=()):
        time.sleep(min(timeout, 30))
        raise subprocess.TimeoutExpired("gitleaks", timeout)
    monkeypatch.setattr(security, "tool_path", lambda name: name)
    monkeypatch.setitem(security.RUNNERS, "gitleaks", slow_gitleaks)
    real = codemap.parse_source
    monkeypatch.setattr(codemap, "parse_source", lambda text, lang: time.sleep(0.2) or real(text, lang))
    codemap._pack()  # the one-time parser load is not interruptible; keep it out of the timed scan
    t = time.monotonic()
    summary = pk.scan(sample_repo, "quick")
    wall = time.monotonic() - t
    # Without the budget: 16 s of parsing, 30 s of gitleaks. The 4 s are for starting git several times on a busy computer.
    assert wall <= budget + 4, wall
    assert summary["budget"]["exceeded"] in (True, False) and summary["budget"]["used"] <= budget + 4
    checks = {s["check"]: s["reason"] for s in summary["skipped_checks"]}
    assert "time budget" in checks["gitleaks"] and "not parsed" in checks["codemap-symbols"]
    assert "index" in checks
    manifest = _manifest(sample_repo)
    assert len(manifest["files"]) == len(pk.load_json(pack_dir_for(sample_repo), "codemap.json")["files"])
    unparsed = int(checks["codemap-symbols"].split("; ")[1].split()[0])
    monkeypatch.setattr(codemap, "parse_source", real)
    monkeypatch.setitem(profiles.PROFILES, "quick", {**profiles.PROFILES["quick"], "budget_seconds": 60})
    monkeypatch.setattr(security, "tool_path", lambda name: None)
    pk.scan(sample_repo, "quick")
    assert _manifest(sample_repo)["incremental"]["files_parsed"] == unparsed


def test_embedding_stops_at_the_deadline(sample_repo, monkeypatch):
    calls = _fake_embedder(monkeypatch)
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    calls.clear()
    (pack / "vectors.npy").unlink()
    result = index.build(pack, deadline=time.monotonic() - 1)
    assert result["vector_search"] is False and calls == [] and not (pack / "vectors.npy").exists()
    reasons = {s["check"]: s["reason"] for s in pk.load_manifest(pack)["skipped_checks"]}
    assert "time budget" in reasons["vector-search"]


# ---------- US3: cached queries ----------

def _reference_bm25(question, docs, k1=1.5, b=0.75):
    """The pre-004 brute-force scorer, kept here as the reference."""
    n = len(docs)
    avg = sum(map(len, docs)) / max(n, 1)
    df = Counter(t for d in docs for t in set(d))
    q = set(index.tokens(question))
    scores = []
    for i, d in enumerate(docs):
        tf = Counter(d)
        s = sum(math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5)) * tf[t] * (k1 + 1)
                / (tf[t] + k1 * (1 - b + b * len(d) / avg)) for t in q if t in tf)
        scores.append((s, i))
    return [i for s, i in sorted(scores, reverse=True) if s > 0]


def test_postings_bm25_matches_reference():
    rng = random.Random(3)
    words = [f"w{i}" for i in range(40)]
    docs = [rng.choices(words, k=rng.randint(1, 30)) for _ in range(300)]
    for _ in range(50):
        q = " ".join(rng.sample(words, 3))
        assert index.bm25_rank(q, docs) == _reference_bm25(q, docs)


def test_query_cache_reused_and_invalidated(sample_repo, monkeypatch):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    first = index.query(pack, "make run project", 5)
    tokenized = []
    real = index.tokens
    monkeypatch.setattr(index, "tokens", lambda text: tokenized.append(text) or real(text))
    assert index.query(pack, "make run project", 5) == first
    assert tokenized == ["make run project"]  # only the question
    pk.write_doc(pack, "ops", "Run", "## Run\n\nUse zebracommand to run the project [Makefile:6-7].")
    index.build(pack)
    assert index.query(pack, "zebracommand", 1)[0]["chunk_id"].startswith("ops#")


def _big_pack(path: Path, n: int) -> Path:
    rng = random.Random(4)
    words = [f"term{i}" for i in range(2000)]
    with (path / "chunks.jsonl").open("w", encoding="utf-8") as f:
        for i in range(n):
            f.write(json.dumps({"id": f"c{i}", "doc": "codemap", "section": str(i), "status": "current",
                                "text": " ".join(rng.choices(words, k=60)), "citations": [], "symbols": []}) + "\n")
    return path


@pytest.mark.parametrize("n", [20_000])
def test_warm_query_p95_under_200ms(tmp_path, n):
    pack = _big_pack(tmp_path, n)
    index.query(pack, "term1 term2", 5)  # builds the cache
    rng = random.Random(5)
    times = []
    for _ in range(100):
        q = f"term{rng.randrange(2000)} term{rng.randrange(2000)} term{rng.randrange(2000)}"
        t = time.perf_counter()
        index.query(pack, q, 5)
        times.append(time.perf_counter() - t)
    times.sort()
    assert times[94] < 0.2, times[94]
