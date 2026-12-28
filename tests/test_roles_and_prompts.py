"""Feature 014: file roles, entry points, tested modules, what a prompt carries, and steering.json."""

import pytest

from ragpack import codemap, llm, steering
from ragpack import pack as pk
from ragpack.paths import pack_dir_for

BIG = codemap.LARGE_DATA_BYTES + 1


@pytest.mark.parametrize("path, size, expected", [
    ("package-lock.json", 10, "generated"), ("app/pnpm-lock.yaml", 10, "generated"), ("uv.lock", 10, "generated"),
    ("Cargo.lock", 10, "generated"), ("go.sum", 10, "generated"), ("web/lib.min.js", 10, "generated"),
    ("web/app.js.map", 10, "generated"), ("src/api.generated.ts", 10, "generated"),
    ("data/rows.csv", 10, "data"), ("tests/rows.jsonl", 10, "data"), ("db/dump.sql", BIG, "data"),
    ("tests/big.json", BIG, "data"), ("feed.xml", BIG, "data"),
    ("db/dump.sql", BIG - 1, "source"), ("app/tauri.conf.json", 10, "source"), ("package.json", BIG, "config"),
    (".github/workflows/test.yml", 10, "config"), (".github/workflows/ci.yaml", 10, "config"),
    ("tests/small.json", 10, "test"), ("tests/test_a.py", BIG, "test"), ("src/map.py", 10, "source"),
    ("src/lock.py", 10, "source"), ("README.md", BIG, "docs"),
])
def test_roles(path, size, expected):
    assert codemap.role(path, size) == expected


def test_role_needs_only_a_path():
    assert codemap.role("src/a.py") == "source"


def test_size_is_counted_in_bytes():
    text = "é" * (codemap.LARGE_DATA_BYTES // 2 + 1)
    assert codemap.entry_from_text("a.json", text, parse=False)["role"] == "data"


@pytest.mark.parametrize("path, text, expected", [
    ("tool.py", 'x = 1\nif __name__ == "__main__":\n    pass\n', True),
    ("tool.py", "if __name__ == '__main__':\n    pass\n", True),
    ("tool.py", """KNOWN = '__name__ == "__main__"' in text\n""", False),
    ("tool.py", "def f():\n    if __name__ == '__main__':\n        pass\n", False),
    ("notes.md", "if __name__ == '__main__':\n", False),
    ("cli.py", "", True),
])
def test_entry_point(path, text, expected):
    assert codemap.entry_from_text(path, text, parse=False)["entry_point"] is expected


def _entry(path, role="source", imports=()):
    return {"path": path, "language": "python", "lines": 1, "role": role, "entry_point": False,
            "import_names": list(imports), "symbols": []}


def test_module_is_tested_by_a_test_file_elsewhere():
    cmap = codemap.assemble([_entry("src/used/a.py"), _entry("src/alone/b.py"),
                             _entry("tests/test_a.py", "test", ["used.a"]), _entry("tools/run.py", imports=["alone.b"])])
    tested = {m["name"]: m["has_tests"] for m in cmap["modules"]}
    assert tested == {"src/used": True, "src/alone": False, "tests": True, "tools": False}


def _scan(repo, files):
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    pk.scan(repo, "quick")
    return pack_dir_for(repo)


def _prompts(pack, monkeypatch, *doc_ids):
    sent = {}
    monkeypatch.setattr(llm, "write_doc", lambda pack, doc_id, title, text, writer: {"ok": True})
    for doc_id in doc_ids:
        monkeypatch.setattr(llm, "_answer", lambda prompt, *a, doc_id=doc_id: sent.update({doc_id: prompt}) or ("x", {}))
        llm._write_one(pack, pk.load_json(pack, "codemap.json"), doc_id, "ollama", None, {})
    return sent


def test_prompts_name_generated_and_data_files_without_content(sample_repo, monkeypatch):
    pack = _scan(sample_repo, {"src/app/yarn.lock": "LOCKED-CONTENT\n", "src/app/rows.csv": "ROW-CONTENT\n",
                               "other/uv.lock": "OTHER-CONTENT\n"})
    sent = _prompts(pack, monkeypatch, "modules/src-app", "overview", "architecture", "usage", "ops")
    for prompt in sent.values():
        assert "-CONTENT" not in prompt and "content not included (do not cite them): " in prompt
        assert "src/app/yarn.lock" in prompt and "src/app/rows.csv" in prompt
    assert "other/uv.lock" not in sent["modules/src-app"] and "other/uv.lock" in sent["overview"]
    assert "### src/app/main.py" in sent["modules/src-app"]
    tree = pk.doc_path(pack, "tree").read_text(encoding="utf-8")
    assert "`yarn.lock`: 1 lines (generated)" in tree and "`rows.csv`: 1 lines (data)" in tree


def test_module_of_only_generated_files_still_gets_a_prompt(sample_repo, monkeypatch):
    pack = _scan(sample_repo, {"locks/uv.lock": "OTHER-CONTENT\n"})
    prompt = _prompts(pack, monkeypatch, "modules/locks")["modules/locks"]
    assert "locks/uv.lock" in prompt and "OTHER-CONTENT" not in prompt


def test_prompt_without_such_files_does_not_mention_them(sample_repo, monkeypatch):
    pack = _scan(sample_repo, {})
    assert "content not included" not in _prompts(pack, monkeypatch, "overview")["overview"]


def test_named_files_are_limited():
    cmap = {"files": [_entry(f"d/{i}.csv", "data") for i in range(llm.MAX_NAMED_FILES + 5)]}
    assert llm._relevant_files("overview", cmap) == []
    assert llm._named("x", llm._without_content("overview", cmap)).endswith("and 5 more.")


def test_steering_file_only_when_it_says_something(sample_repo):
    pack = _scan(sample_repo, {"ragpack.toml": 'focus = "Speed"\n'})
    assert steering.config(pack) == {"focus": "Speed"}
    (sample_repo / "ragpack.toml").write_text("not toml", encoding="utf-8")
    assert pk.scan(sample_repo, "quick")["steering_warnings"] and (pack / "steering.json").is_file()
    (sample_repo / "ragpack.toml").unlink()
    assert pk.scan(sample_repo, "quick")["steering_warnings"] == []
    assert not (pack / "steering.json").exists()
    assert (steering.config(pack), steering.language(pack), steering.page_ids(pack)) == ({}, "en", [])
