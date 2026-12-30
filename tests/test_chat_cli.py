"""Feature 015: commands of the chat and of the data about people, as the desktop app calls them."""

import io
import json
import os
import subprocess
import sys

import pytest

from ragpack import agents, chat, cli, people, reviews, settings, writers
from ragpack import pack as pk


@pytest.fixture
def pack(sample_repo, capsys):
    assert cli.main(["scan", str(sample_repo), "--profile", "quick", "--json"]) == 0
    return json.loads(capsys.readouterr().out)["pack"]


def run(capsys, *args, code=0):
    assert cli.main([*args, "--json"]) == code
    return [json.loads(line) for line in capsys.readouterr().out.splitlines()] if args[0] in ("chat", "sources") and (
        "--progress" in args or args[0] == "chat") else json.loads(capsys.readouterr().out)


@pytest.fixture
def answered(monkeypatch):
    """chat._turn without a model."""
    calls = []

    def turn(pack, question, choice, source, turns, with_people, on_event):
        calls.append((question, choice, source, with_people))
        if on_event:
            on_event({"event": "step", "kind": "search", "text": "x"})
        return {"question": question, "text": "T", "sources": [], "problems": [], "source": source, "provider": "P",
                "profile": "", "asked_model": choice.model, "effort": None, "rating": None}
    monkeypatch.setattr(chat, "_turn", turn)
    return calls


def test_a_question_from_stdin_and_its_history(pack, capsys, monkeypatch, answered):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps({"question": "Đăng nhập?"}) + "\n"))
    step, answer = run(capsys, "chat", pack, "--source=ollama", "--model=m", "--people")
    assert step["event"] == "step" and answer["event"] == "answer" and answer["turn"] == 0
    assert answered == [("Đăng nhập?", writers.Choice(model="m", effort=""), "ollama", True)]
    row = run(capsys, "chats", pack)[0]
    assert (row["id"], row["title"], row["model"]) == (answer["chat_id"], "Đăng nhập?", "m")
    assert run(capsys, "chats", pack, "--rate", row["id"], "0", "wrong") == {"ok": True}
    assert run(capsys, "chats", pack, "--show", row["id"])["turns"][0]["rating"] == "wrong"
    assert run(capsys, "storage", pack)["chats"] == 1
    assert run(capsys, "chats", pack, "--delete", row["id"]) == {"ok": True} and run(capsys, "chats", pack) == []


def test_a_stopped_source_gives_its_reason(pack, capsys, monkeypatch, answered):
    def stop(*a):
        raise writers.WriterStopped("The limit is reached.")
    monkeypatch.setattr(chat, "_turn", stop)
    assert run(capsys, "chat", pack, "Why?", "--source", "ollama", code=1) == [{"error": "The limit is reached."}]
    monkeypatch.setattr("sys.stdin", io.StringIO("no json\n"))
    assert "no question" in run(capsys, "chat", pack, "--source", "ollama", code=1)[0]["error"]


def test_sources_are_told_one_by_one(capsys, monkeypatch):
    row = {"id": "ollama", "name": "Ollama", "provider": "", "state": "ready", "hint": "", "note": "",
           "profiles": [], "models": []}

    def sources(on_source, only):
        on_source(row)
        return [row]
    monkeypatch.setattr(agents, "sources", sources)
    assert run(capsys, "sources", "--progress") == [{"event": "source", **row}, {"sources": [row]}]


def test_a_scan_stores_who_knows_what(pack, capsys, sample_repo):
    found = run(capsys, "person", "list", pack)
    assert found["host"] is None and [p["name"] for p in found["people"]] == ["test"]
    assert found["people"][0]["studied"] is False and found["people"][0]["tokens"] > 0
    assert not (pk.Path(pack) / "map.json").exists()


def test_a_problem_with_the_history_does_not_fail_a_scan(sample_repo, capsys, monkeypatch):
    monkeypatch.setattr(people, "scan", lambda *a: 1 / 0)
    skipped = run(capsys, "scan", str(sample_repo), "--profile", "quick")["skipped_checks"]
    assert {"check": "people", "reason": "ZeroDivisionError"} in skipped


@pytest.fixture
def studied(monkeypatch):
    seen = {}

    def study(pack, person, ask, comments, on_step):
        seen.update(comments=comments, answer=ask("prompt").text)
        people._write_text(people._folder(pack, person) / "handover.md", "# H\n")
        from ragpack import jsonio
        jsonio.write_json(people._folder(pack, person) / "study.json", {"reason": "few"})
        return {"handover": "# H\n", "skill": False, "reason": "few"}
    monkeypatch.setattr(people, "study", study)
    monkeypatch.setattr("ragpack.llm.complete", lambda *a, **k: "written")
    monkeypatch.setattr("ragpack.cli_chat._not_ready", lambda *a: None)
    return seen


def test_studying_others_needs_consent(pack, capsys, studied):
    person = run(capsys, "person", "list", pack)["people"][0]["id"]
    args = ("person", "study", pack, person, "--writer", "own-model")
    assert "agreed" in run(capsys, *args, code=1)["error"] and studied == {}
    assert run(capsys, *args, "--consent") == {"handover": "# H\n", "skill": False, "reason": "few"}
    assert studied == {"comments": None, "answer": "written"}
    assert run(capsys, "person", "show", pack, person) == {"handover": "# H\n", "skill": None, "reason": "few"}
    assert run(capsys, "storage", pack)["people"] == 1
    assert run(capsys, "person", "delete", pack, person) == {"ok": True}
    assert "nothing was written" in run(capsys, "person", "show", pack, person, code=1)["error"]


def test_review_comments_need_a_token_and_an_account(pack, capsys, studied, monkeypatch):
    host = {"kind": "github", "owner": "o", "name": "n"}
    monkeypatch.setattr(reviews, "host", lambda repo: host)
    monkeypatch.setattr(settings, "token", lambda kind: "t" if kind == "github" else None)
    monkeypatch.setattr(reviews, "comments", lambda h, login, token: [login])
    person = run(capsys, "person", "list", pack)["people"][0]["id"]
    args = ("person", "study", pack, person, "--writer", "own-model", "--consent")
    run(capsys, *args)
    assert studied["comments"] is None  # the commit was never pushed, so the host does not know its author
    run(capsys, *args, "--login", "ada")
    assert studied["comments"] == ["ada"]


def test_deleting_a_pack_with_its_chats_and_people(pack, capsys, answered):
    run(capsys, "chat", pack, "Q?", "--source", "ollama")
    run(capsys, "delete", pack, "--yes")
    assert len(chat.chats(pack)) == 1 and people.load(pk.Path(pack))
    chat.delete(pack)


def test_with_chats_removes_them_too(pack, capsys, answered):
    run(capsys, "chat", pack, "Q?", "--source", "ollama")
    run(capsys, "delete", pack, "--yes", "--with-chats")
    assert chat.chats(pack) == [] and people.load(pk.Path(pack)) is None


def test_other_languages_go_through_a_pipe(pack):
    env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
    out = subprocess.run([sys.executable, "-c", "import sys; from ragpack import cli; cli._utf8(); print(sys.stdin.readline())"],
                         input="hủy đơn\n".encode(), capture_output=True, env=env, timeout=60)
    assert out.returncode == 0 and out.stdout.decode("utf-8").strip() == "hủy đơn"


def test_tokens_are_read_from_stdin(capsys, monkeypatch):
    kept = {}
    monkeypatch.setattr("keyring.set_password", lambda s, u, p: kept.update({u: p}))
    monkeypatch.setattr("sys.stdin", io.StringIO("tok\n"))
    assert run(capsys, "settings", "set-token", "github") == {"set": True} and kept == {"github": "tok"}
    assert run(capsys, "settings")["github_token_set"] is True
