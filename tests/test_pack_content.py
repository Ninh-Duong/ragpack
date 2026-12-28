"""Feature 014: partial vectors, vectors of another model, chunks and llms files (FR-004, FR-008, FR-012 to FR-014)."""

import time

import numpy as np
import pytest

from ragpack import index
from ragpack import pack as pk
from ragpack.paths import pack_dir_for


@pytest.fixture
def embedder(monkeypatch):
    """A model that puts every text on the same vector; returns the batches it was given."""
    calls = []

    def embed(texts):
        calls.append(list(texts))
        return np.ones((len(texts), 4), dtype="float32")
    monkeypatch.setattr(index, "embed", embed)
    monkeypatch.setattr(index, "_model_available", lambda: True)
    return calls


def _skipped(pack):
    return {s["check"]: s["reason"] for s in pk.load_manifest(pack)["skipped_checks"]}


def test_finished_vectors_are_kept_and_the_next_build_adds_the_rest(sample_repo, embedder, monkeypatch):
    monkeypatch.setattr(index, "BATCH", 2)
    clock = [0.0]
    pack = pack_dir_for(sample_repo)
    pk.scan(sample_repo, "quick")
    texts = {c["text"] for c in index.load_chunks(pack)}
    (pack / "vectors.npy").unlink()
    embedder.clear()

    class Clock:  # one tick per look: time for exactly one batch
        monotonic = staticmethod(lambda: clock.__setitem__(0, clock[0] + 1) or clock[0])
    with monkeypatch.context() as m:
        m.setattr(index, "time", Clock)
        result = index.build(pack, deadline=1.5)
    assert result["vector_search"] is True and result["embedded"] == 2 and "time budget" in _skipped(pack)["vector-search"]
    rows = np.load(pack / "vectors.npy")
    assert len(rows) == len(index.load_chunks(pack)) and int(rows.any(axis=1).sum()) == 2
    ranked = index.vector_rank(pack, "anything")
    assert len(ranked) == 2 and all(rows[i].any() for i in ranked)  # chunks without a vector are not ranked

    embedder.clear()
    result = index.build(pack)
    assert result["embedded"] == len(texts) - 2 == sum(map(len, embedder)) and result["reused"] == 2
    assert np.load(pack / "vectors.npy").any(axis=1).all() and "vector-search" not in _skipped(pack)


def test_reused_vectors_survive_a_build_without_time(sample_repo, embedder):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    count = len(index.load_chunks(pack))
    pk.write_doc(pack, "ops", "Run", "## Run\n\nInstall with make install [Makefile:1-2].")
    result = index.build(pack, deadline=time.monotonic() - 1)
    rows = np.load(pack / "vectors.npy")
    assert result["vector_search"] and result["reused"] == count == int(rows.any(axis=1).sum()) == len(rows) - 1


def test_vectors_of_another_model_are_not_searched(sample_repo, embedder):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    assert index.vector_rank(pack, "anything")
    pk.save_manifest(pack, {**pk.load_manifest(pack), "embedding_model": index.EMBED_MODEL})  # as in a 1.5 pack
    embedder.clear()
    assert index.vector_rank(pack, "anything") == [] and embedder == []
    assert index.query(pack, "Converter", 1)[0]["chunk_id"] == "file:src/app/main.py"  # keywords still work
    index.build(pack)
    assert pk.load_manifest(pack)["embedding_model"] == index.EMBED_ID and index.vector_rank(pack, "anything")


def test_former_model_folder_is_not_loaded(tmp_path, monkeypatch):
    (tmp_path / "models" / "models--Qdrant--bge-small-en-v1.5-onnx-Q").mkdir(parents=True)
    monkeypatch.setattr(index, "assets_dir", lambda: tmp_path)
    monkeypatch.setattr(index, "_model_cache", {})
    assert not index._model_available() and index.embed(["text"]) is None


def test_llms_files_and_chunks(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    body = "## Run\n\nInstall with `make install` [Makefile:1-2]. Then run it.\n\n## Empty\n\n## Test\n\nRun pytest."
    pk.write_doc(pack, "ops", "Run", body)
    index.build(pack)
    llms, full = ((pack / n).read_text(encoding="utf-8") for n in ("llms.txt", "llms-full.txt"))
    assert "(docs/ops.md): " in llms and "tokens. Install with `make install`.\n" in llms
    assert "(docs/tree.md)" in llms and "tokens. Every folder and file of the repository" in llms
    assert "(docs/security.md)" in llms and "tokens. What the security checks found" in llms
    assert "Install with" in full and "## Folder tree" not in full and "# Security posture" not in full
    ids = {c["id"] for c in index.load_chunks(pack)}
    assert {"ops#run", "ops#test", "tree#folder-tree"} <= ids and "ops#empty" not in ids


@pytest.mark.parametrize(("body", "expected"), [
    ("# Title\n\nIt converts images [src/a.py:1-2], e.g. scans, to text [b.py]. More.",
     "It converts images, e.g. scans, to text."),
    ("# Title\nText right under it", "Text right under it"),
    ("# T\n\n```mermaid\ngraph LR\n```\n\n- a list. No.\n\n| a |\n\n1. one\n\nSee [the guide](docs/a.md) *(inferred)*.",
     "See the guide."),
    ("# T\n\nDự án quét mã. Đây là câu hai.", "Dự án quét mã."),
    ("# T\n\nVersion 1.5 is out! Go.", "Version 1.5 is out!"),
    ("# T\n\n**Bold** start. Next.", "**Bold** start."),
    ("# Only\n\n## Headings", ""), ("", "")])
def test_description(body, expected):
    assert index._description(body) == expected
