import json

import pytest
from conftest import FAKE_AWS_KEY

from ragpack import codemap
from ragpack import pack as pk
from ragpack.paths import pack_dir_for


def _all_text(pack):
    return "".join(p.read_text(encoding="utf-8", errors="ignore") for p in pack.rglob("*") if p.is_file())


def test_scan_writes_pack(sample_repo):
    s = pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    for name in ("manifest.json", "codemap.json", "findings.json", "docs/tree.md", "docs/security.md",
                 "chunks.jsonl", "llms.txt", "llms-full.txt"):
        assert (pack / name).is_file(), name
    pending = {p["doc_id"] for p in s["pending"]}
    assert {"overview", "architecture", "usage", "ops"} <= pending
    assert any(p.startswith("modules/") for p in pending)
    assert {"check": "gitleaks", "reason": "tool not installed"} in s["skipped_checks"]
    man = pk.load_manifest(pack)
    assert man["repo"] == {"name": "demo", "path_hash": man["repo"]["path_hash"]}
    assert str(sample_repo) not in json.dumps(man)


def test_no_secret_value_anywhere(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    assert FAKE_AWS_KEY not in _all_text(pack)
    assert "[REDACTED:aws-access-key]" in pk.read_file(pack, "config.py")
    findings = pk.load_json(pack, "findings.json")
    assert any(f["path"] == "config.py" and f["line"] == 2 and f["type"] == "secret" for f in findings)


def test_non_git_folder_refused(tmp_path):
    with pytest.raises(ValueError):
        pk.scan(tmp_path, "quick")


def test_write_doc_checks_citations(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    bad = pk.write_doc(pack, "ops", "Run", "Run it [Makefile:1-999].")
    assert not bad["ok"] and "outside" in bad["citation_errors"][0]
    missing = pk.write_doc(pack, "ops", "Run", "See [nope/file.py].")
    assert not missing["ok"]
    ok = pk.write_doc(pack, "ops", "Run", "## Run\n\nUse make run [Makefile:6-7].\n\n- Deploy anywhere.")
    assert ok["ok"] and ok["inferred_items"] == 1
    meta, body = pk.read_document(pack / "docs" / "ops.md")
    assert meta["status"] == "written" and meta["inferred"] and "*(inferred)* Deploy" in body
    assert meta["citations"] == ["Makefile:6-7"]


def test_rescan_marks_stale(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    pk.write_doc(pack, "ops", "Run", "Use make run [Makefile:6-7].")
    pk.write_doc(pack, "usage", "Use", "Call helper [src/app/util.py:1-2].")
    (sample_repo / "Makefile").write_text("run:\n\tpython app.py\n", encoding="utf-8")
    pk.scan(sample_repo, "quick")
    status = {d["id"]: d["status"] for d in pk.load_manifest(pack)["documents"]}
    assert status["ops"] == "stale" and status["usage"] == "written"


def test_read_file_rejects_unscanned(sample_repo):
    pk.scan(sample_repo, "quick")
    with pytest.raises(ValueError):
        pk.read_file(pack_dir_for(sample_repo), ".env")


def test_codemap_roles_and_tree(sample_repo):
    files = ["src/app/main.py", "tests/test_main.py", "Makefile", "README.md"]
    cmap = codemap.build_codemap(sample_repo, files)
    by = {f["path"]: f for f in cmap["files"]}
    assert by["src/app/main.py"]["entry_point"] and by["tests/test_main.py"]["role"] == "test"
    assert by["Makefile"]["role"] == "config" and by["README.md"]["role"] == "docs"
    tree = codemap.render_tree(cmap)
    assert "**src/**" in tree and "[src/app/main.py]" in tree and "```mermaid" in tree


def test_codemap_symbols_on_worker_threads(sample_repo, python_parser):
    """MCP tools run on worker threads; symbols must still be found there."""
    from concurrent.futures import ThreadPoolExecutor
    text = (sample_repo / "src/app/main.py").read_text()
    with ThreadPoolExecutor(3) as ex:
        results = list(ex.map(lambda _: codemap.symbols(text, "python"), range(6)))
    assert all(any(s["name"] == "Converter" for s in r) for r in results)


def test_codemap_symbols_when_parser_installed(sample_repo, python_parser):
    syms = codemap.symbols((sample_repo / "src/app/main.py").read_text(), "python")
    kinds = {(s["kind"], s["name"]) for s in syms}
    assert ("class", "Converter") in kinds and ("method", "convert") in kinds and ("function", "main") in kinds


def test_write_doc_redacts_body_and_title(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    body = f"## Config\n\nThe key is set in config [config.py:2-2].\n\nAWS_KEY = '{FAKE_AWS_KEY}'\n"
    assert pk.write_doc(pack, "ops", f"Ops {FAKE_AWS_KEY}", body)["ok"]
    text = pk.doc_path(pack, "ops").read_text(encoding="utf-8")
    assert FAKE_AWS_KEY not in text and "[REDACTED:aws-access-key]" in text


def test_merge_redactions_expands_finding_range():
    finding = {"path": "k.txt", "line": 2, "end_line": 4, "type": "secret"}
    redactions, extra = pk._merge_redactions({}, {"k.txt": 5}, [finding])
    assert redactions == {"k.txt": [2, 3, 4]} and extra == []
    redactions, _ = pk._merge_redactions({}, {"k.txt": 5}, [{"path": "k.txt", "line": 5, "type": "secret"}])
    assert redactions == {"k.txt": [5]}
    redactions, _ = pk._merge_redactions({}, {"k.txt": 5}, [{"path": "k.txt", "line": 9, "type": "secret"}])
    assert redactions == {}  # a line past the end of the file is not a line of the file


def test_merge_redactions_matches_redact_text():
    from ragpack.redact import redact_text
    text = "a = 1\npassword = '" + "hunter2" * 2 + "'\nb = 2\nc = 3\n"
    hits = redact_text(text)[1]
    redactions, extra = pk._merge_redactions({"x.py": hits}, {"x.py": 4}, [{"path": "x.py", "line": 3, "type": "secret"}])
    assert redactions["x.py"] == [h["line"] for h in redact_text(text, {3})[1]]
    assert [(f["line"], f["rule"]) for f in extra] == [(2, "generic-secret")]


def test_version_like_brackets_are_not_citations():
    counts = {"src/app/main.py": 14}
    for text in ("Needs Python [3.11].", "Since [v1.0].", "Fixed in [2.0.1]."):
        _, _, errors, _ = pk.check_citations(text, counts)
        assert errors == [], text
    for text in ("See [missing.toml].", "See [src/x.py:1-2]."):
        _, _, errors, _ = pk.check_citations(text, counts)
        assert len(errors) == 1, text


def test_uncited_table_rows_labeled_inferred():
    counts = {"Makefile": 7}
    body = ("| Command | Effect |\n|---|---|\n| make run | runs it [Makefile:4-5] |\n"
            "| make deploy | deploys |\n| *(inferred)* make x | y |")
    labeled, count = pk.label_inferred(body, counts)
    lines = labeled.splitlines()
    assert lines[0] == "| Command | Effect |" and lines[1] == "|---|---|"
    assert lines[2] == "| make run | runs it [Makefile:4-5] |"
    assert lines[3] == "| *(inferred)* make deploy | deploys |"
    assert lines[4] == "| *(inferred)* make x | y |"
    assert count == 1


def test_a_horizontal_rule_is_no_statement():
    assert pk.label_inferred("Text.\n\n---\n\n***", {}) == ("*(inferred)* Text.\n\n---\n\n***", 1)
