import json

from conftest import FAKE_AWS_KEY
from test_write_run import CONCEPTS

from ragpack import index, llm, steering
from ragpack import pack as pk
from ragpack.paths import pack_dir_for

VALID = """focus = "The image conversion path"
instructions = "Name every command with its Makefile source."
language = "vi"

[[pages]]
id = "Data Model"
title = "Data model"
brief = "Tables and their relations."
"""


def _write(repo, text):
    (repo / "ragpack.toml").write_text(text, encoding="utf-8")


def test_valid_file(tmp_path):
    _write(tmp_path, VALID)
    config, warnings = steering.load(tmp_path)
    assert warnings == []
    assert config["focus"] == "The image conversion path" and config["language"] == "vi"
    assert config["pages"] == [{"id": "data-model", "title": "Data model", "brief": "Tables and their relations."}]


def test_missing_file(tmp_path):
    assert steering.load(tmp_path) == ({}, [])


def test_problems_are_warnings(tmp_path):
    pages = "".join(f'[[pages]]\nid = "p{i}"\ntitle = "T"\nbrief = "B"\n' for i in range(12))
    _write(tmp_path, f'focus = 3\nlanguage = "not a tag!"\nextra = 1\ninstructions = "{"x" * 2100}"\n'
                     '[[pages]]\nid = "p0"\ntitle = "dup"\nbrief = "B"\ncolor = "red"\n'
                     '[[pages]]\nid = "q"\nbrief = "no title"\n' + pages)
    config, warnings = steering.load(tmp_path)
    text = " | ".join(warnings)
    for expected in ("focus: expected", "language: expected", "unknown key 'extra'", "instructions: cut to 2000",
                     "unknown key 'color'", "pages[1].title: expected", "duplicate", "only the first 10"):
        assert expected in text, expected
    assert "focus" not in config and "language" not in config and len(config["instructions"]) == 2000
    assert len(config["pages"]) == 10


def test_invalid_toml_is_a_warning(tmp_path):
    _write(tmp_path, "focus = [unclosed\n")
    config, warnings = steering.load(tmp_path)
    assert config == {} and "not valid TOML" in warnings[0]


def test_secret_in_steering_is_redacted(tmp_path):
    _write(tmp_path, f'instructions = """Use the key\nAWS key {FAKE_AWS_KEY}\n"""\n')
    config, _ = steering.load(tmp_path)
    assert FAKE_AWS_KEY not in json.dumps(config) and "[REDACTED:" in config["instructions"]


def test_scan_applies_steering(sample_repo):
    _write(sample_repo, "unknown_key = true\n" + VALID)
    s = pk.scan(sample_repo, "quick")
    briefs = {p["doc_id"]: p["brief"] for p in s["pending"]}
    assert briefs["pages/data-model"].startswith("Data model: Tables and their relations.")
    assert all("The image conversion path" in b and "Makefile source" in b and "'vi'" in b for b in briefs.values())
    assert s["steering_warnings"] == ["unknown key 'unknown_key'"]
    pack = pack_dir_for(sample_repo)
    assert pk.load_manifest(pack)["language"] == "vi"
    r = pk.write_doc(pack, "pages/data-model", "Data model", "## Tables\n\nNo tables; config only [config.py:1-1].")
    assert r["ok"]
    index.build(pack)
    chunk = next(c for c in index.load_chunks(pack) if c["doc"] == "pages/data-model")
    assert chunk["language"] == "vi"


def test_without_steering_scan_is_unchanged(sample_repo):
    s = pk.scan(sample_repo, "quick")
    assert s["steering_warnings"] == []
    assert next(p for p in s["pending"] if p["doc_id"] == "overview")["brief"] == pk.BRIEFS["overview"]
    assert pk.load_manifest(pack_dir_for(sample_repo))["language"] == "en"


def test_own_model_prompt_has_steering(sample_repo, monkeypatch):
    _write(sample_repo, VALID)
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    prompts = []

    def fake_complete(prompt, provider, model=None, **kw):
        prompts.append(prompt)
        return CONCEPTS if 'Write the "concepts"' in prompt else "## Facts\n\nIt converts images [README.md:3-3]."

    monkeypatch.setattr(llm, "complete", fake_complete)
    results = llm.generate(pack, "ollama")
    assert all(r["ok"] for r in results)
    page = next(p for p in prompts if '"pages/data-model"' in p)
    assert "Tables and their relations." in page and "The image conversion path" in page
    assert all("Makefile source" in p for p in prompts)
