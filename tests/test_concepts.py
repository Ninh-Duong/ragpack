"""Feature 015: concepts, conventions, bottom-up order, the light model, related documents and the skill."""
# ruff: noqa: F811 - tests take the imported fixtures by name

import json
import re

import pytest
from conftest import FAKE_AWS_KEY
from test_write_run import CONCEPTS, GOOD, agent, pack  # noqa: F401 - fixtures

from ragpack import agentfiles, cli, codemap, concepts, llm, mcp_server, validate, writers
from ragpack import pack as pk
from ragpack.paths import pack_dir_for


def _file(path, imports=(), **extra):
    return {"path": path, "lines": 20, "role": "source", "imports": list(imports), **extra}


CMAP = {"modules": [{"name": "a"}, {"name": "b"}],
        "files": [_file("a/one.py", ["b/two.py"]), _file("b/two.py"),
                  _file("b/guess.sql", ["a/one.py"], inferred_imports=["a/one.py"])]}


def _reply(**changes):
    data = {"concepts": [{"name": "Scan", "purpose": "Reads files.", "files": ["a/one.py:1-9"]},
                         {"name": "Pack", "purpose": "Holds results.", "files": ["b/two.py:2", "b/two.py"]},
                         {"name": "Guess", "purpose": "A query.", "files": ["b/guess.sql"]}],
            "relations": [{"from": "Pack", "to": "Scan", "verb": "is made by"},
                          {"from": "Guess", "to": "Scan", "verb": "reads"}],
            "reading_order": ["Pack"]}
    return json.dumps({**data, **changes})


def _errors(text):
    return validate.mermaid(text, {f["path"] for f in CMAP["files"]})


# ---------- build and render ----------

def test_relations_are_compared_with_the_graph():
    built = concepts.build(f"Here it is:\n```json\n{_reply()}\n```", CMAP)
    certain, guessed = built["relations"]
    assert certain["certain"] and certain["evidence"] == ["a/one.py"]  # the import goes the other way
    assert not guessed["certain"] and guessed["evidence"] == []  # a guess between equal names is no proof
    assert built["reading_order"] == ["Pack", "Scan", "Guess"]


def test_render_cites_and_draws():
    text = concepts.render(concepts.build(_reply(), CMAP))
    assert "## Pack\n\nHolds results. [b/two.py:2-2] [b/two.py]" in text
    assert "- **Pack** is made by **Scan**: from code [a/one.py]" in text and "- **Guess** reads **Scan**\n" in text
    assert 'c1 -->|"is made by"| c0' in text and 'c2 -.->|"reads"| c0' in text
    assert "1. Pack [b/two.py:2-2]\n2. Scan" in text and _errors(text) == ([], [])


@pytest.mark.parametrize("name", ['A "quoted" name', "List<T>", "x] --> y[", "a`b`;c|d", "end", "```", "[a/one.py:1-99]",
                                  "C# {x}", "two\nlines", "Tiếng Việt"])
def test_the_diagram_is_valid_for_any_name(name):
    try:
        built = concepts.build(_reply(concepts=[
            {"name": name, "purpose": "```\n# A | purpose", "files": ["a/one.py"]},
            {"name": "Other", "purpose": "- B", "files": ["b/two.py"]}],
            relations=[{"from": name, "to": "Other", "verb": name}], reading_order=[name]), CMAP)
    except ValueError as e:
        assert name == "```" and "needs a name" in str(e)
        return
    text = concepts.render(built)
    assert _errors(text)[0] == [] and text.count("```") == 2
    assert pk.check_citations(text, {"a/one.py": 20, "b/two.py": 20})[2] == []


ONE = {"name": "Scan", "purpose": "Reads.", "files": ["a/one.py"]}


@pytest.mark.parametrize("reply, wrong", [
    ("no JSON", '"concepts" must be a list'), ("{broken}", "not one valid JSON"), ("{" * 5000 + "}", "not one valid JSON"),
    (_reply(concepts=[]), "0 concepts; give 1 to 12"),
    (_reply(concepts=[{**ONE, "name": f"N{i}"} for i in range(13)], relations=[], reading_order=[]), "13 concepts"),
    (_reply(concepts=[ONE, ONE], relations=[], reading_order=[]), "same name"),
    (_reply(concepts=[{**ONE, "files": ["gone.py:1-2"]}], relations=[], reading_order=[]), "gone.py:1-2: file not in"),
    (_reply(concepts=[{**ONE, "files": ["a/one.py:5-21"]}], relations=[], reading_order=[]), "lines outside 1-20"),
    (_reply(concepts=[{**ONE, "files": ["a/one.py:0"]}], relations=[], reading_order=[]), "lines outside 1-20"),
    (_reply(concepts=[{**ONE, "files": []}], relations=[], reading_order=[]), "at least one file"),
    (_reply(concepts=[{**ONE, "files": [1]}]), '"files" must be a list of strings'),
    (_reply(concepts=[{**ONE, "purpose": None}], relations=[], reading_order=[]), "a purpose"),
    (_reply(concepts=["Scan"]), "must be a list of objects"), (_reply(relations=None), '"relations" must be a list'),
    (_reply(relations=[{"from": "Scan", "to": "Nobody", "verb": "x"}]), '"Scan" to "Nobody"'),
    (_reply(relations=[{"from": "Scan", "to": "Scan", "verb": "x"}]), "two different"),
    (_reply(reading_order=["Nobody"]), '"Nobody" is not a concept'),
])
def test_wrong_answers_are_named(reply, wrong):
    with pytest.raises(ValueError, match=re.escape(wrong)):
        concepts.build(reply, CMAP)


def test_a_larger_repository_needs_five_concepts():
    large = {"modules": [], "files": CMAP["files"] + [_file(f"c/{i}.py") for i in range(concepts.SMALL_REPOSITORY)]}
    assert "The 5 to 12" in concepts.brief(large) and "The 1 to 12" in concepts.brief(CMAP)
    with pytest.raises(ValueError, match="3 concepts; give 5 to 12"):
        concepts.build(_reply(), large)


# ---------- the documents ----------

def test_concepts_are_stored_as_a_checked_document(pack):
    data = json.loads(CONCEPTS)
    data["concepts"][0]["purpose"] += f" Key {FAKE_AWS_KEY}"
    assert pk.write_doc(pack, "concepts", "Concepts", json.dumps(data))["ok"]
    meta, body = pk.read_document(pk.doc_path(pack, "concepts"))
    assert "- *(inferred)* **Runner** starts **Helper**" in body and meta["inferred"]
    assert FAKE_AWS_KEY not in body and "src/app/util.py:1-2" in meta["citations"]
    bad = pk.write_doc(pack, "concepts", "Concepts", CONCEPTS.replace("util.py:1-2", f"{FAKE_AWS_KEY}.py"))
    assert not bad["ok"] and "REDACTED" in bad["citation_errors"][0] and FAKE_AWS_KEY not in str(bad)


def test_an_old_pack_gets_the_new_documents_on_the_next_scan(sample_repo, pack):
    manifest = pk.load_manifest(pack)
    manifest["documents"] = [d for d in manifest["documents"] if d["id"] not in ("concepts", "conventions")]
    pk.save_manifest(pack, manifest)
    assert "concepts" not in {d["id"] for d in llm.documents(pack)}
    assert concepts.related(pack).get("overview", []) == []
    pending = [p["doc_id"] for p in pk.scan(sample_repo, "quick")["pending"]]
    assert pending[0] == "concepts" and "conventions" in pending
    assert [i.startswith("modules/") for i in pending[1:3]] == [True, True]


def test_concepts_get_one_correction_and_do_not_stop_the_run(pack, agent):
    agent.reply = lambda doc_id, prompt: '{"concepts": 1}' if doc_id == "concepts" else GOOD
    results = {r["doc_id"]: r for r in llm.generate(pack, "claude-code")}
    assert results.pop("concepts")["error"] == "no valid list of concepts after a second try"
    assert {r["status"] for r in results.values()} == {"written"}
    first, second = next(asked for _, asked in agent.sessions if 'Write the "concepts"' in asked[0])
    assert '"reading_order"' in first and "Use \"## \" section headings" not in first
    assert '"concepts" must be a list of objects' in second


def test_stages_and_module_summaries(pack, agent):
    events = []
    agent.reply = lambda doc_id, prompt: "The app runs [Makefile:4-5]. " * 200 if doc_id.startswith("modules/") else GOOD
    llm.generate(pack, "claude-code", on_event=events.append)
    order = [(e["status"], pk.write_stage(e["doc_id"])) for e in events]
    assert [stage for _, stage in order] == sorted(stage for _, stage in order)
    prompts = {p.split('Write the "')[1].split('"')[0]: p for p in agent.prompts}
    for doc_id in ("overview", "architecture"):
        part = prompts[doc_id].split("Module documents, already checked")[1]
        assert "modules/src-app:\n# Src app" in part and "modules/tests:\n" in part
        assert len(part) < 2 * llm.SUMMARY_CHARS + 200 and re.search(r"(runs|app|The|\]\.)$", part)
    assert not any("already checked" in prompts[i] for i in ("usage", "ops", "concepts", "modules/tests"))


def test_summaries_are_bounded_and_only_of_written_documents(pack, monkeypatch):
    for doc_id in ("modules/src-app", "modules/tests"):
        pk.write_doc(pack, doc_id, "T", GOOD)
    pk.jsonio.update_json(pack / "manifest.json", lambda m: next(
        d for d in m["documents"] if d["id"] == "modules/tests").update(status="stale") or m)
    text = llm._summaries(pack, "overview")
    assert "modules/src-app" in text and "modules/tests" not in text
    monkeypatch.setattr(llm, "SUMMARIES_CHARS", 20)
    assert len(llm._summaries(pack, "overview")) < 130


def _models(pack):
    return {d["id"]: d["writer"]["model"] for d in pk.load_manifest(pack)["documents"] if "writer" in d}


def test_the_light_model_writes_only_modules(pack, agent):
    docs = ["overview", "modules/src-app", "concepts"]
    llm.generate(pack, "claude-code", docs=docs, choice=writers.Choice("", "strong", "high"), light_model="light")
    chosen = {asked[0].split('Write the "')[1].split('"')[0]: choice for choice, asked in agent.sessions}
    assert chosen["modules/src-app"] == writers.Choice("", "light", "high")
    assert chosen["overview"] == chosen["concepts"] == writers.Choice("", "strong", "high")
    asked = len(agent.prompts)
    with pytest.raises(ValueError, match="model name"):
        llm.generate(pack, "claude-code", docs=docs, light_model="--flag")
    assert len(agent.prompts) == asked


@pytest.mark.parametrize("light, expected", [("light", "light"), ("", "strong"), (None, "strong")])
def test_the_writer_names_the_model_of_an_own_model(pack, monkeypatch, light, expected):
    monkeypatch.setattr(llm, "complete", lambda prompt, provider, model=None, **kw: GOOD)
    llm.generate(pack, "ollama", "strong", docs=["overview", "modules/src-app"], light_model=light)
    assert _models(pack) == {"overview": "strong", "modules/src-app": expected}


# ---------- related documents ----------

def test_related_documents_from_imports_and_concepts(pack):
    cmap = pk.load_json(pack, "codemap.json")
    for f in cmap["files"]:
        f["imports"] = ["src/app/main.py"] if f["path"] == "tests/test_main.py" else []
    pk.jsonio.write_json(pack / "codemap.json", codemap.assemble(cmap["files"]))
    for doc_id in ("modules/src-app", "modules/tests", "overview"):
        pk.write_doc(pack, doc_id, doc_id.title(), GOOD)
    pk.write_doc(pack, "concepts", "Concepts", CONCEPTS)
    pk.write_doc(pack, "ops", "Ops", "See [src/app/util.py:1-2].")
    before = {p: p.read_bytes() for p in pack.rglob("*") if p.is_file()}
    related = concepts.related(pack)["modules/src-app"]
    assert related[0] == {"doc_id": "modules/tests", "title": "Modules/Tests", "why": "imports this module"}
    assert {"doc_id": "ops", "title": "Ops", "why": "shares Helper"} in related
    assert {"doc_id": "concepts", "title": "Concepts", "why": "shares Helper, Runner"} in related
    assert "overview" not in {r["doc_id"] for r in related}
    assert concepts.related(pack)["modules/tests"][0]["why"] == "imported by this module"
    assert "usage" not in concepts.related(pack)  # pending, unknown
    assert before == {p: p.read_bytes() for p in pack.rglob("*") if p.is_file()}


# ---------- skill ----------

RULES = "## Commands\n\n- Run it with `make run` [Makefile:4-5].\n\n## Avoid\n\n- Never edit `build/`."


def test_skill_holds_the_conventions(sample_repo, pack, tmp_path):
    out = tmp_path / "skills" / "demo-knowledge"
    with pytest.raises(ValueError, match="'conventions' is not written"):
        agentfiles.write_skill(pack, out)
    assert not out.exists() and "## Commands" not in agentfiles.skill_md(pack)
    pk.write_doc(pack, "conventions", "Conventions", RULES)
    text = agentfiles.skill_md(pack)
    assert text.index("## How to use") < text.index("## Commands") < text.index("## Avoid") < text.index("## References")
    path = agentfiles.write_skill(pack, out)
    text = path.read_text(encoding="utf-8")
    assert path == out / "SKILL.md" and text.startswith("---\nname: demo-knowledge\ndescription: ")
    assert "`make run` [Makefile:4-5]" in text and "- *(inferred)* Never edit" in text and "](" not in text
    assert text.count("\n# ") == 1 and str(pack_dir_for(sample_repo)) not in text


def test_skill_replaces_itself_but_no_other_skill(pack, tmp_path):
    pk.write_doc(pack, "conventions", "Conventions", RULES)
    path = agentfiles.write_skill(pack, tmp_path)
    assert agentfiles.write_skill(pack, tmp_path) == path
    path.write_text("---\nname: mine\n---\n", encoding="utf-8")
    with pytest.raises(ValueError, match="another SKILL.md"):
        agentfiles.write_skill(pack, tmp_path)
    assert "mine" in path.read_text(encoding="utf-8")


def test_skill_command_and_related_in_show_and_get_doc(pack, tmp_path, capsys):
    pk.write_doc(pack, "conventions", "Conventions", RULES)
    pk.write_doc(pack, "concepts", "Concepts", CONCEPTS)
    pk.write_doc(pack, "modules/src-app", "App", GOOD)
    cli.main(["skill", str(pack), "--out", str(tmp_path), "--json"])
    assert json.loads(capsys.readouterr().out) == {"path": str(tmp_path / "SKILL.md")}
    cli.main(["show", str(pack), "--json"])
    docs = json.loads(capsys.readouterr().out)["documents"]
    assert docs["modules/src-app"]["related"][0]["doc_id"] == "concepts" and "related" not in docs["usage"]
    text = mcp_server.get_doc(str(pack), "modules/src-app")
    assert "## Related documents\n\n- concepts (Concepts): shares " in text
    assert "Related" not in mcp_server.get_doc(str(pack), "tree")
