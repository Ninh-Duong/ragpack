"""Feature 007: freshness per cited range, re-anchoring and `ragpack check`."""

import json
import subprocess
from collections import Counter
from pathlib import Path

from conftest import FAKE_AWS_KEY

from ragpack import cli, freshness
from ragpack import pack as pk
from ragpack.paths import pack_dir_for

MAIN = "src/app/main.py"
BODY = f"## Convert\n\nThe Converter class converts a path to upper case [{MAIN}:4-6]. See [README.md]."


def _add_all(repo: Path) -> None:
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)


def _edit(repo: Path, path: str, fn) -> None:
    p = repo / path
    p.write_text(fn(p.read_text(encoding="utf-8").split("\n")) if callable(fn) else fn, encoding="utf-8")


def _lines(fn):
    return lambda lines: "\n".join(fn(lines))


def _setup(repo: Path, doc_id: str = "usage", body: str = BODY) -> Path:
    pk.scan(repo, "quick")
    pack = pack_dir_for(repo)
    assert pk.write_doc(pack, doc_id, "Usage", body)["ok"]
    return pack


def _entry(pack: Path, doc_id: str = "usage") -> dict:
    return next(d for d in pk.load_manifest(pack)["documents"] if d["id"] == doc_id)


def _meta(pack: Path, doc_id: str = "usage") -> tuple[dict, str]:
    return pk.read_document(pk.doc_path(pack, doc_id))


# ---------- US1: freshness per range ----------

def test_write_doc_stores_anchors(sample_repo):
    pack = _setup(sample_repo)
    meta, _ = _meta(pack)
    anchor = meta["anchors"][f"{MAIN}:4-6"]
    assert len(anchor) == 16 and int(anchor, 16) >= 0
    assert meta["anchors"]["README.md"] is None
    assert _entry(pack)["anchors"] == meta["anchors"]
    assert pk.load_manifest(pack)["pack_format_version"] == pk.PACK_FORMAT_VERSION


def test_unrelated_edit_keeps_document_written(sample_repo):
    pack = _setup(sample_repo)
    _edit(sample_repo, MAIN, _lines(lambda ls: ls[:13] + ["    main(sys.argv)"] + ls[14:]))
    pk.scan(sample_repo, "quick")
    assert _entry(pack)["status"] == "written"


def test_inserted_lines_reanchor_citation(sample_repo):
    pack = _setup(sample_repo)
    _edit(sample_repo, MAIN, _lines(lambda ls: ["import os", "import re"] + ls))
    pk.scan(sample_repo, "quick")
    entry, (meta, body) = _entry(pack), _meta(pack)
    assert entry["status"] == "written"
    assert f"[{MAIN}:6-8]" in body and f"[{MAIN}:4-6]" not in body
    assert f"{MAIN}:6-8" in meta["citations"] and f"{MAIN}:6-8" in meta["anchors"]
    assert set(entry["anchors"]) == {f"{MAIN}:6-8", "README.md"}
    chunks = [json.loads(line) for line in (pack / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    assert any(f"{MAIN}:6-8" in c["citations"] for c in chunks)  # the scan rebuilt the index


def test_changed_range_marks_stale(sample_repo):
    pack = _setup(sample_repo)
    _edit(sample_repo, MAIN, _lines(lambda ls: ls[:5] + ["        return path.lower()"] + ls[6:]))
    pk.scan(sample_repo, "quick")
    entry = _entry(pack)
    assert entry["status"] == "stale" and entry["stale_citations"] == [f"{MAIN}:4-6"]
    pk.scan(sample_repo, "quick")  # stays stale until rewritten
    assert _entry(pack)["status"] == "stale"
    assert pk.write_doc(pack, "usage", "Usage", BODY.replace("upper", "lower"))["ok"]
    assert _entry(pack)["status"] == "written" and "stale_citations" not in _entry(pack)


def test_whole_file_citation_keeps_file_level(sample_repo):
    pack = _setup(sample_repo)
    _edit(sample_repo, "README.md", "# demo\n\nConverts images to text, fast.\n")
    pk.scan(sample_repo, "quick")
    assert _entry(pack)["stale_citations"] == ["README.md"]


def test_removed_file_marks_stale(sample_repo):
    pack = _setup(sample_repo)
    (sample_repo / MAIN).unlink()
    _add_all(sample_repo)
    pk.scan(sample_repo, "quick")
    assert _entry(pack)["status"] == "stale"


def test_document_without_anchors_keeps_file_level_staleness(sample_repo):
    pack = _setup(sample_repo)
    meta, body = _meta(pack)
    del meta["anchors"]
    pk.write_document(pack, meta, body)
    pk.jsonio.update_json(pack / "manifest.json", lambda m: [d.pop("anchors", None) for d in m["documents"]] and m)
    _edit(sample_repo, MAIN, _lines(lambda ls: ls[:13] + ["    main(sys.argv)"] + ls[14:]))
    pk.scan(sample_repo, "quick")
    assert _entry(pack)["status"] == "stale" and _entry(pack)["stale_citations"] == [MAIN]


def test_module_document_rule_kept(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    module = next(d["id"] for d in pk.load_manifest(pack)["documents"] if d["id"].startswith("modules/src"))
    assert pk.write_doc(pack, module, "App", BODY)["ok"]
    _edit(sample_repo, "src/app/util.py", "def helper(x):\n    return x * 3\n")
    pk.scan(sample_repo, "quick")
    assert _entry(pack, module)["status"] == "stale"


def test_rescan_with_anchors_reads_a_changed_file_once_and_again_for_its_code(sample_repo, monkeypatch):
    import builtins
    import io
    _setup(sample_repo)
    _edit(sample_repo, MAIN, _lines(lambda ls: ["import os"] + ls))
    reads, real_open = Counter(), io.open

    def counted_open(file, *a, **k):
        if isinstance(file, str | Path):
            reads[Path(file).resolve()] += 1
        return real_open(file, *a, **k)
    monkeypatch.setattr(io, "open", counted_open)
    monkeypatch.setattr(builtins, "open", counted_open)
    pk.scan(sample_repo, "quick")
    assert reads[(sample_repo / MAIN).resolve()] == 2
    others = [n for path, n in reads.items() if path.is_relative_to(sample_repo) and path.name != "main.py"
              and ".git" not in path.parts]  # the settings of git are not scanned
    assert max(others) <= 1


def test_find_range_prefers_nearest_match():
    lines = ["a", "x", "y", "b", "x", "y", "c", "x", "y"]
    digest = freshness.range_hash(["x", "y"])
    assert freshness.find_range(lines, 2, digest, 7) == 8
    assert freshness.find_range(lines, 2, digest, 4) == 5
    assert freshness.find_range(lines, 2, freshness.range_hash(["q"]), 1) is None
    assert freshness.range_hash(["  x   y "]) == freshness.range_hash(["x y"])  # whitespace normalised


def test_locate_keeps_citation_form():
    lines = ["new", "a", "b"]
    assert freshness.locate(lines, "f.py:1", freshness.range_hash(["a"])) == "f.py:2"
    assert freshness.locate(lines, "f.py:1-2", freshness.range_hash(["a", "b"])) == "f.py:2-3"
    assert freshness.locate(lines, "f.py:2-3", freshness.range_hash(["a", "b"])) == "same"
    assert freshness.locate(lines, "f.py:3-4", freshness.range_hash(["zz", "b"])) == "changed"


def test_apply_moves_replaces_in_one_pass(sample_repo):
    pack = _setup(sample_repo, body=f"First [{MAIN}:1-2] then [{MAIN}:4-6] and [{MAIN}:1-2] again.")
    entry = _entry(pack)
    freshness.apply_moves(pack, entry, {f"{MAIN}:1-2": f"{MAIN}:4-6", f"{MAIN}:4-6": f"{MAIN}:9-11"})
    meta, body = _meta(pack)
    assert body.count(f"[{MAIN}:4-6]") == 2 and body.count(f"[{MAIN}:9-11]") == 1
    assert meta["citations"] == [f"{MAIN}:4-6", f"{MAIN}:9-11"] and set(entry["anchors"]) == set(meta["anchors"])


# ---------- US2: ragpack check ----------

def _check(repo: Path, *flags: str, capsys) -> tuple[int, dict]:
    code = cli.main(["check", str(repo), "--json", *flags])
    return code, json.loads(capsys.readouterr().out)


def test_check_fresh_pack(sample_repo, capsys):
    _setup(sample_repo)
    code, r = _check(sample_repo, "--exit-code", capsys=capsys)
    assert code == 0 and r["ok"] and r["documents"] == r["fresh"] >= 3
    assert set(r) == {"ok", "documents", "fresh", "stale", "broken_citations", "moved_citations"}


def test_check_changed_range_fails(sample_repo, capsys):
    _setup(sample_repo)
    _edit(sample_repo, MAIN, _lines(lambda ls: ls[:5] + ["        return path.lower()"] + ls[6:]))
    code, r = _check(sample_repo, "--exit-code", capsys=capsys)
    assert code == 1 and not r["ok"]
    usage = next(s for s in r["stale"] if s["doc_id"] == "usage")
    assert usage["reasons"] == [f"{MAIN}:4-6: cited lines changed"]
    assert _check(sample_repo, capsys=capsys)[0] == 0  # without --exit-code


def test_check_moved_citation_passes(sample_repo, capsys):
    _setup(sample_repo, body=f"The Converter class converts a path [{MAIN}:4-6].")
    _edit(sample_repo, MAIN, _lines(lambda ls: ["import os"] + ls))
    code, r = _check(sample_repo, "--exit-code", capsys=capsys)
    assert {"doc_id": "usage", "citation": f"{MAIN}:4-6", "now": f"{MAIN}:5-7"} in r["moved_citations"]
    assert not any(s["doc_id"] == "usage" for s in r["stale"])
    assert all(s["doc_id"] in ("tree", "modules/src-app") for s in r["stale"])  # unanchored: file changed
    assert code == (0 if r["ok"] else 1)


def test_check_broken_citations(sample_repo, capsys):
    _setup(sample_repo, body="Install with pip [Makefile:1-2]. Run the converter [src/app/util.py:1-2].")
    (sample_repo / "src/app/util.py").unlink()
    _edit(sample_repo, "Makefile", "x\n")
    code, r = _check(sample_repo, "--exit-code", capsys=capsys)
    broken = {(b["citation"], b["reason"]) for b in r["broken_citations"] if b["doc_id"] == "usage"}
    assert ("src/app/util.py:1-2", "file not found in the repository") in broken
    assert ("Makefile:1-2", "lines outside 1-1") in broken
    assert code == 1


def test_check_legacy_document_uses_file_hash(sample_repo, capsys):
    pack = _setup(sample_repo)
    meta, body = _meta(pack)
    del meta["anchors"]
    pk.write_document(pack, meta, body)
    _edit(sample_repo, MAIN, _lines(lambda ls: ls[:13] + ["    main(sys.argv)"] + ls[14:]))
    _, r = _check(sample_repo, capsys=capsys)
    usage = next(s for s in r["stale"] if s["doc_id"] == "usage")
    assert f"{MAIN}:4-6: file changed since the last scan" in usage["reasons"]


def test_check_module_document(sample_repo, capsys):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    module = next(d["id"] for d in pk.load_manifest(pack)["documents"] if d["id"].startswith("modules/src"))
    assert pk.write_doc(pack, module, "App", BODY)["ok"]
    _edit(sample_repo, "src/app/util.py", "def helper(x):\n    return x * 3\n")
    _, r = _check(sample_repo, capsys=capsys)
    reasons = next(s["reasons"] for s in r["stale"] if s["doc_id"] == module)
    assert reasons == ["module file src/app/util.py changed or removed since the last scan"]


def test_check_prints_no_content(sample_repo, capsys):
    pack = _setup(sample_repo, body="The region is configured in config [config.py:1-2].")
    _edit(sample_repo, "config.py", f"REGION = 'eu'\nAWS_KEY = '{FAKE_AWS_KEY}'\n")
    for flags in (["--json"], []):
        cli.main(["check", str(pack), *flags])
        out = capsys.readouterr().out
        assert FAKE_AWS_KEY not in out and "REGION" not in out and "Converter" not in out
    meta, _ = _meta(pack)
    assert FAKE_AWS_KEY not in json.dumps(meta)


def test_check_text_output(sample_repo, capsys):
    _setup(sample_repo)
    _edit(sample_repo, MAIN, _lines(lambda ls: ls[:5] + ["        return path.lower()"] + ls[6:]))
    assert cli.main(["check", str(sample_repo), "--exit-code"]) == 1
    out = capsys.readouterr().out
    assert "stale usage" in out and f"{MAIN}:4-6: cited lines changed" in out
