import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from ragpack import index, jsonio
from ragpack import pack as pk
from ragpack.paths import pack_dir_for


def test_update_json_from_threads_keeps_every_update(tmp_path):
    target = tmp_path / "data.json"
    jsonio.write_json(target, {"n": []})

    def add(i):
        jsonio.update_json(target, lambda d: {"n": [*d["n"], i]})

    with ThreadPoolExecutor(8) as ex:
        list(ex.map(add, range(40)))
    assert sorted(json.loads(target.read_text(encoding="utf-8"))["n"]) == list(range(40))


def test_update_json_uses_default_for_missing_file(tmp_path):
    target = tmp_path / "sub" / "new.json"
    jsonio.update_json(target, lambda d: d + [1], default=[])
    assert json.loads(target.read_text(encoding="utf-8")) == [1]


def test_failed_update_leaves_old_file(tmp_path):
    target = tmp_path / "data.json"
    jsonio.write_json(target, {"ok": True})

    def boom(_):
        raise RuntimeError("stop")

    with pytest.raises(RuntimeError):
        jsonio.update_json(target, boom)
    assert json.loads(target.read_text(encoding="utf-8")) == {"ok": True}
    assert not list(tmp_path.glob("*.tmp"))


def test_unserializable_data_leaves_old_file(tmp_path):
    target = tmp_path / "data.json"
    jsonio.write_json(target, {"ok": True})
    with pytest.raises(TypeError):
        jsonio.write_json(target, {"bad": object()})
    assert json.loads(target.read_text(encoding="utf-8")) == {"ok": True}
    assert not list(tmp_path.glob("*.tmp"))


def test_lock_timeout_names_the_file(tmp_path, monkeypatch):
    target = tmp_path / "data.json"
    monkeypatch.setattr(jsonio, "LOCK_TIMEOUT", 0.2)
    held, release = threading.Event(), threading.Event()

    def holder():
        with jsonio.locked(target):
            held.set()
            release.wait(5)

    t = threading.Thread(target=holder)
    t.start()
    held.wait(5)
    try:
        with pytest.raises(TimeoutError, match="data.json"), jsonio.locked(target):
            pass
    finally:
        release.set()
        t.join()


def test_update_json_across_processes(tmp_path):
    import subprocess
    import sys
    target = tmp_path / "data.json"
    jsonio.write_json(target, [])
    code = ("import sys; from ragpack import jsonio\n"
            "for i in range(10): jsonio.update_json(sys.argv[1], lambda d: d + [sys.argv[2] + str(i)])")
    procs = [subprocess.Popen([sys.executable, "-c", code, str(target), f"p{n}-"]) for n in range(4)]
    assert all(p.wait(60) == 0 for p in procs)
    assert len(json.loads(target.read_text(encoding="utf-8"))) == 40


def _pending_docs(repo, n=8):
    for name in ("m1", "m2", "m3", "m4"):  # extra modules: 4 model docs + 5 module docs on quick
        (repo / name).mkdir()
        (repo / name / "a.py").write_text("X = 1\n", encoding="utf-8")
    pk.scan(repo, "quick")
    pack = pack_dir_for(repo)
    ids = [d["id"] for d in pk.load_manifest(pack)["documents"] if d["status"] == "pending"
           and d["id"] != "concepts"]  # its body is JSON
    assert len(ids) >= n
    return pack, ids[:n]


def test_parallel_write_doc_keeps_every_document(sample_repo):
    pack, ids = _pending_docs(sample_repo)
    for _ in range(20):
        manifest = pk.load_manifest(pack)
        for d in manifest["documents"]:
            if d["id"] in ids:
                d["status"] = "pending"
        pk.save_manifest(pack, manifest)
        with ThreadPoolExecutor(8) as ex:
            results = list(ex.map(lambda i: pk.write_doc(pack, i, i, "Text [README.md:1-1]."), ids))
        assert all(r["ok"] for r in results)
        status = {d["id"]: d["status"] for d in pk.load_manifest(pack)["documents"]}
        assert all(status[i] == "written" for i in ids), status
    assert pk.load_manifest(pack)["pack_format_version"] == pk.PACK_FORMAT_VERSION


def _module_doc_after(repo, change) -> str:
    pk.scan(repo, "quick")
    pack = pack_dir_for(repo)
    doc = pk.module_doc_id("src/app")
    assert pk.write_doc(pack, doc, "App", "The app module [README.md:1-1].")["ok"]
    change(repo)
    pk.scan(repo, "quick")
    return {d["id"]: d["status"] for d in pk.load_manifest(pack)["documents"]}[doc]


def test_added_file_marks_module_doc_stale(sample_repo):
    add = lambda r: (r / "src/app/extra.py").write_text("Y = 2\n", encoding="utf-8")  # noqa: E731
    assert _module_doc_after(sample_repo, add) == "stale"


def test_removed_file_marks_module_doc_stale(sample_repo):
    assert _module_doc_after(sample_repo, lambda r: (r / "src/app/util.py").unlink()) == "stale"


def test_unrelated_change_keeps_module_doc_written(sample_repo):
    add = lambda r: (r / "NOTES.md").write_text("notes\n", encoding="utf-8")  # noqa: E731
    assert _module_doc_after(sample_repo, add) == "written"


def test_stale_doc_hits_carry_status(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    pk.write_doc(pack, "ops", "Run", "## Run\n\nUse make run to run the project [Makefile:6-7].")
    index.build(pack)
    hits = [h for h in index.query(pack, "make run project", 10) if h["chunk_id"].startswith("ops#")]
    assert hits and all(h["status"] == "current" for h in hits)
    (sample_repo / "Makefile").write_text("run:\n\tpython app.py\n", encoding="utf-8")
    pk.scan(sample_repo, "quick")
    hits = index.query(pack, "make run project", 10)
    assert any(h["chunk_id"].startswith("ops#") for h in hits)
    assert all(h["status"] == ("stale" if h["chunk_id"].startswith("ops#") else "current") for h in hits)


def test_format_1_0_chunk_reads_current(tmp_path):
    chunk = {"id": "ops#run", "doc": "ops", "section": "Run", "text": "run the project with make",
             "citations": [], "symbols": [], "language": "en"}
    (tmp_path / "chunks.jsonl").write_text(json.dumps(chunk) + "\n", encoding="utf-8")
    assert index.query(tmp_path, "run project", 1)[0]["status"] == "current"


def test_write_doc_during_scan_is_kept(sample_repo, monkeypatch):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    real = pk._write_fixed_docs

    def write_then_agent(*args):  # an agent writes while the rescan is between reading and saving
        real(*args)
        assert pk.write_doc(pack, "overview", "Overview", "## Purpose\n\nConverts images [README.md:3-3].")["ok"]

    monkeypatch.setattr(pk, "_write_fixed_docs", write_then_agent)
    pk.scan(sample_repo, "quick")
    status = {d["id"]: d["status"] for d in pk.load_manifest(pack)["documents"]}
    assert status["overview"] == "written"


def test_write_doc_reports_redacted_lines(sample_repo):
    from conftest import FAKE_AWS_KEY
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    r = pk.write_doc(pack, "overview", "Overview", f"## Keys\n\nKey {FAKE_AWS_KEY} [README.md:1-1].\n\nRun it [Makefile:4-5].")
    assert r["ok"] and r["redacted_lines"] == 1


def test_query_reads_stale_status_from_manifest(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    pk.write_doc(pack, "ops", "Ops", "## Run\n\nRun with make run [Makefile:4-5].")
    index.build(pack)
    with jsonio.locked(pack / "manifest.json"):  # a rescan marked it stale but skipped the index stage
        man = pk.load_manifest(pack)
        next(d for d in man["documents"] if d["id"] == "ops")["status"] = "stale"
        pk.save_manifest(pack, man)
    hit = next(h for h in index.query(pack, "make run", 5) if h["chunk_id"].startswith("ops#"))
    assert hit["status"] == "stale"


def test_scan_holds_the_pack_and_is_refused_while_another_run_has_it(sample_repo):
    seen = []

    def probe(stage, status, elapsed):
        with pytest.raises(ValueError, match="another run"), pk.run_lock(pack_dir_for(sample_repo)):
            pass
        seen.append(stage)

    pk.scan(sample_repo, "quick", on_stage=probe)
    before = pk.load_manifest(pack_dir_for(sample_repo))
    with pk.run_lock(pack_dir_for(sample_repo)), pytest.raises(ValueError, match="another run"):
        pk.scan(sample_repo, "quick")
    assert "list" in seen and pk.load_manifest(pack_dir_for(sample_repo)) == before


def test_a_folder_that_is_no_repository_leaves_no_pack_folder(tmp_path):
    with pytest.raises(ValueError):
        pk.scan(tmp_path, "quick")
    assert not pack_dir_for(tmp_path).exists()
