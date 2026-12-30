"""Feature 013: which documents are written, their estimate, one correction per session, tokens used."""
# ruff: noqa: F811 - tests take the imported fixtures by name

import json
import subprocess

import pytest
from test_write_run import BAD, GOOD, agent, pack  # noqa: F401 - fixtures

from ragpack import cli, llm, writers
from ragpack import pack as pk
from ragpack.paths import pack_dir_for

ALL = ["overview", "concepts", "architecture", "usage", "ops", "conventions", "modules/src-app", "modules/tests"]


def _add(repo, files):
    for name, text in files.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)
    pk.scan(repo, "deep")
    return pack_dir_for(repo)


def _rows(pack):
    return {d["id"]: d for d in llm.documents(pack)}


def _entry(pack, doc_id):
    return next(d for d in pk.load_manifest(pack)["documents"] if d["id"] == doc_id)


# ---------- selection and estimate ----------

def test_default_selection(sample_repo):
    pack = _add(sample_repo, {
        "ragpack.toml": '[[pages]]\nid = "specs"\ntitle = "Specs"\nbrief = "What is planned"\n',
        ".github/workflows/ci.yml": "on: push\n", "docs/a.md": "a\n", "specs/plan.py": "x = 1\n", "lib/spec/run.py": "x = 1\n",
        "guide/a.md": "a\n", "guide/b.rst": "b\n", "tools/run.py": "x = 1\n", "tools/README.md": "a\n",
        "special/run.py": "x = 1\n"})
    rows = _rows(pack)
    assert not {"tree", "security"} & set(rows)
    assert {i for i, d in rows.items() if not d["selected"]} == {
        "modules/.github", "modules/docs", "modules/specs", "modules/lib-spec", "modules/guide", "modules/tests"}
    assert {"overview", "pages/specs", "modules/src-app", "modules/tools", "modules/special"} <= set(rows)
    assert all(set(d) == {"id", "status", "tokens", "selected"} and d["tokens"] > 0 for d in rows.values())


def test_written_documents_are_off_and_stale_ones_on(sample_repo, pack):
    for doc_id in ("modules/tests", "ops", "usage"):
        assert pk.write_doc(pack, doc_id, "T", GOOD if doc_id != "usage" else "Text [README.md:1].")["ok"]
    (sample_repo / "Makefile").write_text("changed:\n\techo\n", encoding="utf-8")
    pk.scan(sample_repo, "quick")
    rows = _rows(pack)
    assert [(rows[i]["status"], rows[i]["selected"]) for i in ("modules/tests", "ops", "usage", "overview")] == [
        ("stale", True), ("stale", True), ("written", False), ("pending", True)]


def test_estimate_is_close_to_the_prompt_and_reads_no_file(sample_repo, agent, monkeypatch):
    pack = _add(sample_repo, {"src/app/big.py": "value = 1  # some text\n" * 3000,
                              **{f"src/app/f{i}.py": "name = 'x'\n" * 400 for i in range(5)}})
    llm.generate(pack, "claude-code", docs=["overview", "modules/src-app"])
    sent = {p.split('Write the "')[1].split('"')[0]: len(p) / 4 for p in agent.prompts}
    monkeypatch.setattr(llm, "read_file", None)
    rows = _rows(pack)
    for doc_id, tokens in sent.items():
        assert abs(rows[doc_id]["tokens"] - tokens) < 0.05 * tokens + 20


def test_estimate_keeps_the_limit_of_the_prompt(sample_repo, monkeypatch):
    pack = _add(sample_repo, {f"src/app/f{i}.py": "name = 'x'\n" * 400 for i in range(5)})
    full = _rows(pack)["modules/src-app"]["tokens"]
    monkeypatch.setattr(llm, "AGENT_CONTEXT_CHARS", 7000)
    assert _rows(pack)["modules/src-app"]["tokens"] < full / 2


def test_estimate_after_a_file_was_deleted(sample_repo, pack):
    before = _rows(pack)["modules/src-app"]["tokens"]
    (sample_repo / "src/app/main.py").unlink()
    assert 0 < _rows(pack)["modules/src-app"]["tokens"] < before


# ---------- what is written ----------

def test_only_chosen_documents_in_manifest_order(pack, agent):
    results = llm.generate(pack, "claude-code", docs=["ops", "overview", "ops"])
    assert [r["doc_id"] for r in results] == ["overview", "ops"]
    assert {i for i, d in _rows(pack).items() if d["status"] == "written"} == {"overview", "ops"}
    assert llm.generate(pack, "claude-code", docs=[]) == []
    assert [r["doc_id"] for r in llm.generate(pack, "claude-code")] == [i for i in ALL if i not in ("overview", "ops")]


@pytest.mark.parametrize("unknown", ["nope", "tree", "../overview"])
def test_unknown_document_is_refused_before_anything_starts(pack, agent, unknown):
    with pytest.raises(ValueError, match="no document"):
        llm.generate(pack, "claude-code", docs=["overview", unknown])
    assert agent.prompts == []


def test_rewrite_replaces_the_text_only_when_it_passes(pack, agent):
    assert pk.write_doc(pack, "ops", "Ops", "Old text [Makefile:1].")["ok"]
    path, entry = pk.doc_path(pack, "ops"), _entry(pack, "ops")
    old = path.read_bytes()

    def fail(doc_id, prompt):
        raise writers.WriterFailed("no answer")

    for agent.reply in (lambda *a: BAD, fail):
        assert llm.generate(pack, "claude-code", docs=["ops"])[0]["status"] == "failed"
        assert path.read_bytes() == old and _entry(pack, "ops") == entry
    agent.reply = lambda *a: GOOD
    assert llm.generate(pack, "claude-code", docs=["ops"])[0]["status"] == "written"
    assert "runs with make" in path.read_text(encoding="utf-8") and "Old text" not in path.read_text(encoding="utf-8")


# ---------- one correction, tokens ----------

def _bad_then_good(agent):
    answers = [BAD, GOOD]
    agent.reply = lambda *a: answers.pop(0)
    agent.tokens = lambda asked: {"input": 1000 * asked, "output": 10 * asked}


def test_correction_stays_in_the_session_without_the_code(pack, agent):
    _bad_then_good(agent)
    result = llm.generate(pack, "claude-code", docs=["ops"])[0]
    assert result["status"] == "written" and len(agent.sessions) == 1
    first, second = agent.sessions[0][1]
    assert "### Makefile" in first and "pip install" in first
    assert "[Makefile:1-999]" in second and "Only cite files shown earlier" in second and "whole document body" in second
    assert len(second) < 1000 and "### " not in second and "pip install" not in second
    assert result["tokens"] == {"input": 2000, "output": 20}  # the session reports its sum


def test_lost_session_sends_the_whole_prompt_again(pack, agent):
    agent.lost = True
    _bad_then_good(agent)
    result = llm.generate(pack, "claude-code", docs=["ops"])[0]
    assert result["status"] == "written" and [len(asked) for _, asked in agent.sessions] == [1, 1]
    first, second = agent.prompts
    assert second.startswith(first) and "invalid citations" in second
    assert result["tokens"] == {"input": 2000, "output": 20}  # two sessions
    assert _entry(pack, "ops")["writer"]["tokens"] == result["tokens"]


@pytest.mark.parametrize("lost", [False, True])
def test_at_most_one_correction(pack, agent, lost):
    agent.lost, agent.reply = lost, lambda *a: BAD
    result = llm.generate(pack, "claude-code", docs=["ops"])[0]
    assert result["status"] == "failed" and len(agent.prompts) == 2


def test_tokens_of_a_lost_session_can_be_unknown(pack, agent):
    _bad_then_good(agent)
    answers = [None, {"input": 5, "output": 5}]
    agent.lost, agent.tokens = True, lambda asked: answers.pop(0)
    assert llm.generate(pack, "claude-code", docs=["ops"])[0]["tokens"] is None


def test_tokens_in_the_manifest(sample_repo, pack, agent):
    agent.tokens = lambda asked: {"input": 1200, "output": 34}
    llm.generate(pack, "claude-code", docs=["ops"])
    agent.tokens = lambda asked: None
    result = llm.generate(pack, "claude-code", docs=["usage"])[0]
    writer = {"kind": "agent", "name": "claude-code", "model": "test-model"}
    used = {**writer, "tokens": {"input": 1200, "output": 34}}
    assert _entry(pack, "ops")["writer"] == used and pk.read_document(pk.doc_path(pack, "ops"))[0]["writer"] == used
    assert _entry(pack, "usage")["writer"] == writer and result["tokens"] is None
    assert pk.load_manifest(pack)["writer"] == writer
    pk.scan(sample_repo, "quick")
    assert _entry(pack, "ops")["writer"] == used


def test_own_model_corrects_with_the_whole_prompt(pack, monkeypatch):
    prompts = []
    monkeypatch.setattr(llm, "complete", lambda prompt, *a, **k: prompts.append(prompt) or (BAD if len(prompts) == 1 else GOOD))
    result = llm.generate(pack, "ollama", docs=["ops"])[0]
    assert result["status"] == "written" and result["tokens"] is None and prompts[1].startswith(prompts[0])


def test_the_choice_reaches_the_session(pack, agent, monkeypatch):
    chosen = writers.Choice("", "opus", "max")
    llm.generate(pack, "claude-code", docs=["ops"], choice=chosen)
    assert agent.sessions[0][0] == chosen
    monkeypatch.setattr(writers, "choice", lambda agent_id: ("saved", agent_id))
    llm.generate(pack, "claude-code", docs=["ops"])
    assert agent.sessions[1][0] == ("saved", "claude-code")


# ---------- command line ----------

def _json(capsys):
    return json.loads(capsys.readouterr().out)


def test_generate_docs_flag(pack, agent, capsys):
    run = ["generate", str(pack), "--writer", "claude-code", "--json"]
    assert cli.main([*run, "--docs", "ops, overview,ops"]) == 0
    assert [r["doc_id"] for r in _json(capsys)] == ["overview", "ops"]
    assert cli.main(run) == 0
    assert [r["doc_id"] for r in _json(capsys)] == ["concepts", "architecture", "usage", "conventions", "modules/src-app"]
    assert cli.main([*run, "--docs", "default"]) == 0 and _json(capsys) == []
    assert cli.main([*run, "--docs", "all"]) == 0
    assert [r["doc_id"] for r in _json(capsys)] == ["modules/tests"]
    asked = len(agent.prompts)
    assert cli.main([*run, "--docs", "ops,nope"]) == 1
    assert "nope" in _json(capsys)["error"] and len(agent.prompts) == asked


def test_scan_reports_unknown_documents(sample_repo, agent, capsys):
    run = ["scan", str(sample_repo), "--profile", "quick", "--json", "--writer", "claude-code"]
    assert cli.main([*run, "--docs", "ops,modules/gone"]) == 0
    s = _json(capsys)
    assert [(d["doc_id"], d["status"]) for d in s["documents"]] == [("ops", "written"), ("modules/gone", "skipped")]
    assert "no such document" in s["documents"][1]["error"]
    assert [p["doc_id"] for p in s["pending"]] == sorted([i for i in ALL if i != "ops"], key=pk.write_stage)
    assert cli.main(run) == 0
    s = _json(capsys)
    assert [p["doc_id"] for p in s["pending"]] == ["modules/tests"] and len(s["documents"]) == 6


def test_plain_output_shows_the_tokens(sample_repo, agent, capsys):
    agent.tokens = lambda asked: {"input": 1200, "output": 34}
    run = ["scan", str(sample_repo), "--profile", "quick", "--writer", "claude-code"]
    assert cli.main([*run, "--docs", "ops,usage"]) == 0
    assert "Tokens used: 2,400 input, 68 output" in capsys.readouterr().out
    agent.tokens = lambda asked: None
    assert cli.main(["generate", str(pack_dir_for(sample_repo)), "--writer", "claude-code", "--docs", "ops"]) == 0
    assert "Tokens used: Unknown" in capsys.readouterr().out
    rows = [("written", {"input": 1, "output": 2}), ("failed", None), ("skipped", None)]
    line = cli._tokens_line([{"status": status, "tokens": tokens} for status, tokens in rows])
    assert line == "\nTokens used: 1 input, 2 output; Unknown for 1 of 2 documents"


def test_documents_command(pack, capsys):
    assert cli.main(["documents", str(pack), "--json"]) == 0
    assert _json(capsys) == llm.documents(pack)
    assert cli.main(["documents", str(pack)]) == 0
    assert "(estimate)" in capsys.readouterr().out
