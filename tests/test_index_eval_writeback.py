import subprocess
import time

import numpy as np

from ragpack import evaluate, index, writeback
from ragpack import pack as pk
from ragpack.paths import pack_dir_for


def _written_pack(repo):
    pk.scan(repo, "quick")
    pack = pack_dir_for(repo)
    pk.write_doc(pack, "ops", "Run and operate",
                 "## Run\n\nInstall with make install [Makefile:1-2] and run the project with make run [Makefile:4-5].")
    pk.write_doc(pack, "overview", "Overview", "## Purpose\n\nThe project converts images to text [README.md:3-3].")
    index.build(pack)
    return pack


def test_query_finds_ops_and_symbols(sample_repo, python_parser):
    pack = _written_pack(sample_repo)
    top = [h["chunk_id"] for h in index.query(pack, "how do I run this project?", 3)]
    assert "ops#run" in top
    assert index.query(pack, "Converter", 1)[0]["chunk_id"] == "file:src/app/main.py"
    man = pk.load_manifest(pack)
    assert any(s["check"] == "vector-search" for s in man["skipped_checks"])
    assert "converts images to text" in (pack / "llms.txt").read_text()


def test_hybrid_with_vectors(sample_repo, monkeypatch):
    monkeypatch.setattr(index, "embed", lambda texts: np.ones((len(texts), 4), dtype="float32"))
    pack = _written_pack(sample_repo)
    assert (pack / "vectors.npy").is_file()
    assert index.query(pack, "make run", 1)


def test_query_speed_10k_chunks():
    docs = [index.tokens(f"chunk {i} about module{i % 50} function handler{i}") for i in range(10_000)]
    start = time.monotonic()
    index.bm25_rank("handler42 module2", docs)
    assert time.monotonic() - start < 1.0


def test_eval_check_and_record(sample_repo):
    pack = _written_pack(sample_repo)
    items = [{"question": "How do I run it?", "answer": "make run", "evidence": ["Makefile:4-5"]},
             {"question": "What license?", "answer": "MIT", "evidence": ["LICENSE"]}]
    checked = evaluate.eval_check(pack, items)
    assert checked[0]["citation_match"] and not checked[1]["citation_match"]
    r = evaluate.eval_record(pack, [{"index": 0, "judge": "supported"}, {"index": 1, "judge": "supported"}])
    assert r == {"score": 0.5, "total": 2, "supported": 1}


def test_writeback_patch_applies_and_repo_untouched(sample_repo):
    pack = _written_pack(sample_repo)
    before = subprocess.run(["git", "-C", str(sample_repo), "status", "--porcelain"], capture_output=True, text=True).stdout
    r = writeback.write_back(pack, sample_repo)
    assert all(f.startswith("ragpack/.ai-context/") for f in r["files"])
    assert "ragpack/.ai-context/repo_path.json" not in r["files"]
    check = subprocess.run(["git", "-C", str(sample_repo), "apply", "--check", r["patch_path"]], capture_output=True, text=True)
    assert check.returncode == 0, check.stderr
    after = subprocess.run(["git", "-C", str(sample_repo), "status", "--porcelain"], capture_output=True, text=True).stdout
    assert before == after
