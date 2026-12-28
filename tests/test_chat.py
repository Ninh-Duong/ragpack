"""Feature 015: the chat. Tools and ledger, check of an answer, correction, history, evaluation (AC-5, AC-6)."""

import contextlib
import json
import subprocess
import sys

import pytest

from ragpack import agents, chat, chat_tools, writers
from ragpack import pack as pk
from ragpack.chat_tools import Toolbox, read_ledger

CHOICE = writers.Choice(model="m", effort="low")
GOOD = "The converter returns the path in upper case [src/app/main.py:4-6]."


@pytest.fixture
def pack(sample_repo, python_parser):
    return pk.Path(pk.scan(sample_repo, "quick")["pack"])


class Model:
    """A model that calls tools and answers from a script: each step is ([(tool, arguments)], text or an error)."""

    def __init__(self, *steps):
        self.steps, self.prompts = list(steps), []

    def session(self, source, choice, instructions, toolbox, on_step=None):
        self.toolbox, self.instructions = toolbox, instructions
        return contextlib.nullcontext(self)

    def ask(self, prompt):
        self.prompts.append(prompt)
        calls, text = self.steps.pop(0)
        self.results = [self.toolbox.call(name, arguments) for name, arguments in calls]
        if isinstance(text, Exception):
            raise text
        return writers.Answer(text, "model-1", {"input": 10, "output": 5})


SEARCH = ("search", {"queries": ["Converter convert upper"]})


@pytest.fixture
def model(monkeypatch):
    def use(*steps):
        fake = Model(*steps)
        monkeypatch.setattr(agents, "session", fake.session)
        return fake
    return use


# ---------- tools and ledger ----------

def test_a_search_returns_numbered_code_and_notes_its_lines(pack, tmp_path):
    box = Toolbox(pack, tmp_path / "ledger")
    text = box.call("search", {"queries": ["class Converter"], "kind": "code"})
    assert "4: class Converter:" in text
    call = read_ledger(tmp_path / "ledger")[0]
    assert call["tool"] == "search" and any(s[0] == "src/app/main.py" and s[1] <= 4 <= s[2] for s in call["sources"])


@pytest.mark.parametrize(("name", "arguments"), [
    ("shell", {"command": "dir"}), ("search", {}), ("search", {"queries": "text"}), ("search", {"queries": [1]}),
    ("search", {"queries": ["x"], "kind": "web"}), ("read_file", {"path": "../outside.txt"}), ("read_file", {"path": ".env"}),
    ("read_file", {"path": "README.md", "start": "x"}), ("get_doc", {"doc_id": "../manifest"}), ("people", {}),
    ("get_findings", {"min_severity": "none"}), ("read_file", {"path": "README.md", "pack": "other"})])
def test_wrong_calls_give_an_error_and_no_source(pack, tmp_path, name, arguments):
    assert Toolbox(pack, tmp_path / "ledger").call(name, arguments).startswith("error: ")
    assert read_ledger(tmp_path / "ledger") == []


def test_tools_hide_secrets(pack, tmp_path):
    from conftest import FAKE_AWS_KEY
    box = Toolbox(pack, tmp_path / "ledger")
    text = box.call("read_file", {"path": "config.py"}) + box.call("search", {"queries": ["AWS_KEY " + FAKE_AWS_KEY]})
    assert "REDACTED" in text and FAKE_AWS_KEY not in text + (tmp_path / "ledger").read_text(encoding="utf-8")


def test_an_unreadable_file_does_not_show_a_local_path(pack, sample_repo, tmp_path):
    (sample_repo / "README.md").unlink()
    (sample_repo / "README.md").mkdir()
    text = Toolbox(pack, tmp_path / "ledger").call("read_file", {"path": "README.md"})
    assert text == "error: this file cannot be read any more"


def test_the_ledger_only_holds_what_was_returned(pack, tmp_path, monkeypatch):
    box = Toolbox(pack, tmp_path / "ledger")
    assert box.call("read_file", {"path": "README.md"}, room=5) == chat_tools.NO_ROOM and read_ledger(box.ledger) == []
    monkeypatch.setattr(chat_tools, "MAX_RESULT", 60)
    text = box.call("search", {"queries": ["Converter helper"], "kind": "code"})
    shown = [line[4:].split(" ")[0] for line in text.split("\n") if line.startswith("### ")]
    assert read_ledger(box.ledger)[0]["titles"] == shown


def test_findings_about_secrets_are_not_masked_away(pack, tmp_path):
    pk.jsonio.write_json(pack / "findings.json", [{"severity": "high", "type": "secret", "rule": "generic-api-key",
                                                   "path": "config.py", "line": 1}])
    assert "[config.py:1] high, secret, generic-api-key" in Toolbox(pack, tmp_path / "l").call("get_findings", {})


def test_calls_are_limited(pack, tmp_path, monkeypatch):
    monkeypatch.setattr(chat_tools, "MAX_CALLS", 1)
    box = Toolbox(pack, tmp_path / "ledger")
    assert not box.call(*SEARCH).startswith("error")
    assert "no more tool calls" in box.call(*SEARCH)


def test_people_are_only_there_when_switched_on(pack, tmp_path):
    from ragpack import people
    people.save(pack, {"people": [{"id": "0123456789", "name": "Ann", "modules": [
        {"name": "src/app", "commits": 3, "share": 1.0, "last": "2026-01-01"}]}]})
    assert "people" not in {s["name"] for s in Toolbox(pack, tmp_path / "a").specs()}
    box = Toolbox(pack, tmp_path / "b", people=True)
    assert "--people" in box.server() and "Ann: 3 commits" in box.call("people", {"module": "src"})


def test_the_mcp_server_offers_the_same_tools(pack, tmp_path):
    ledger = tmp_path / "ledger"
    command = Toolbox(pack, ledger).server()
    assert command[0] == sys.executable
    messages = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                    "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "read_file", "arguments": {
                    "path": "README.md"}}}]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8") as server:
        answers = {}
        for m in messages:
            server.stdin.write(json.dumps(m) + "\n")
            server.stdin.flush()
            if "id" in m:
                reply = json.loads(server.stdout.readline())
                answers[reply["id"]] = reply["result"]
        server.stdin.close()
    assert [t["name"] for t in answers[2]["tools"]] == [s["name"] for s in chat_tools.SPECS]
    assert "1: # demo" in answers[3]["content"][0]["text"]
    assert read_ledger(ledger)[0]["sources"] == [["README.md", 1, 5]]


# ---------- check ----------

LEDGER = [{"tool": "search", "arguments": {}, "titles": [], "sources": [["src/app/main.py", 1, 10], ["src/app/util.py", 1, 2]]}]


@pytest.mark.parametrize("text", [
    GOOD,
    "`Converter.convert` makes it upper case [src/app/main.py:5-6].",
    "`Converter` is the main class [src/app/main.py:6].",  # the object around the cited line
    "The parts are:\n\n- `helper` doubles [src/app/util.py:1-2]\n- `Converter` [src/app/main.py:4]",
    "| Name | File |\n|---|---|\n| `helper` | [src/app/util.py:1] |",
    "See [src/app/main.py] for `main`.",
    "**`Converter`** does it.\n\n" + GOOD,  # a summary of what the next sentence shows
    "Hàm `helper` nhân đôi giá trị [src/app/util.py:1-2].",
    "It reads `Converter[0:10]` [and/or] more [src/app/main.py:4-6].",  # no sources, only brackets
])
def test_grounded_answers_pass(pack, text):
    assert chat.check(text, LEDGER, pack) == []


@pytest.mark.parametrize(("text", "reason"), [
    ("It is there [src/app/gone.py:1].", "not in the scanned repository"),
    ("It is there [src/app/main.py:90].", "has only"),
    ("It is there [src/app/main.py:12-13].", "no tool returned these lines"),
    ("It is there [Makefile:1].", "no tool returned these lines"),
    ("`Printer` writes it [src/app/main.py:4-6].", "not in the cited lines: Printer"),
    ("It uses load_settings here [src/app/main.py:4-6].", "load_settings"),
    (GOOD + "\n\nThen `helper` runs.", "no source is given"),
    ("It works well.", "the answer names no source"),
    ("`[dbo].[NoSuchTable]` holds it [src/app/main.py:4-6].", "NoSuchTable"),
    ("`Nope.convert` makes it upper case [src/app/main.py:4-6].", "Nope"),
    ("`Convert` does it [src/app/main.py:4-4].", "Convert"),  # only a part of the name Converter
    ("## Billing\n`NoSuchThing` bills [src/app/main.py:4-6].", "NoSuchThing"),
    (GOOD + "\n\nThe OrderService bills it.", "no source is given"),
])
def test_wrong_statements_are_found(pack, text, reason):
    assert any(reason in p["reason"] for p in chat.check(text, LEDGER, pack))


def test_sources_of_earlier_answers_can_be_cited_again(pack):
    assert chat.check("Run it [Makefile:4-5].", LEDGER, pack, [["Makefile", 4, 5]]) == []


def test_other_forms_of_a_source_are_understood():
    assert chat._tidy("A [`a/b.py:1-2`] b [`a/b.py`:3] c [a/b.py:1–9] d [a/b.py:1,5-6].") == (
        "A [a/b.py:1-2] b [a/b.py:3] c [a/b.py:1-9] d [a/b.py:1] [a/b.py:5-6].")
    assert chat._tidy("`[dbo].[T]` and `x[1:2]`") == "`[dbo].[T]` and `x[1:2]`"


def test_a_path_with_brackets_can_be_cited():
    known = {"app/[id]/page.py": 9}
    assert chat._cites("It is there [app/[id]/page.py:1-2].", known) == ["app/[id]/page.py:1-2"]


def test_lines_of_a_changed_file_count_as_the_tools_showed_them(pack, sample_repo):
    main = sample_repo / "src/app/main.py"
    ledger = [{"tool": "read_file", "arguments": {}, "titles": [], "sources": [["src/app/main.py", 1, 30]]}]
    main.write_text("\n" * 25 + "def added():\n    pass\n", encoding="utf-8")
    assert chat.check("`added` is new [src/app/main.py:26-27].", ledger, pack) == []
    assert chat.check("`Converter` was there [src/app/main.py:4-6].", ledger, pack) == []


# ---------- one question ----------

def test_an_answer_is_stored_with_its_steps_and_sources(pack, model):
    fake, events = model(([SEARCH], GOOD)), []
    turn = chat.answer(pack, "What does the converter do?", CHOICE, "claude-api", on_event=events.append)
    assert turn["found"] and turn["problems"] == [] and turn["model"] == "model-1" and turn["turn"] == 0
    assert turn["sources"] == [{"path": "src/app/main.py", "start": 4, "end": 6}] and turn["provider"] == "Anthropic"
    assert turn["searched"] == ["Converter convert upper"]
    assert {"event": "step", "kind": "search", "text": "Converter convert upper"} in events
    assert "Modules: " in fake.prompts[0] and fake.prompts[0].endswith("Question: What does the converter do?")
    assert chat.load(pack, turn["chat_id"])["turns"][0]["text"] == GOOD


def test_a_follow_up_gets_the_earlier_turns(pack, model):
    fake = model(([SEARCH], GOOD), ([SEARCH], GOOD))
    first = chat.answer(pack, "What does it do?", CHOICE, "claude-api")
    second = chat.answer(pack, "And who calls it?", CHOICE, "ollama", first["chat_id"])
    assert second["turn"] == 1 and "Earlier question: What does it do?" in fake.prompts[1] and GOOD in fake.prompts[1]
    assert [c["source"] for c in chat.chats(pack)] == ["ollama"]


def test_answers_about_people_are_not_sent_when_the_switch_is_off(pack, model):
    fake = model(([SEARCH], GOOD + "\n\nAnn knows it best."), ([SEARCH], GOOD), ([SEARCH], GOOD))
    chat_id = chat.answer(pack, "Who?", CHOICE, "claude-api", people=True)["chat_id"]
    chat.answer(pack, "Why?", CHOICE, "claude-api", chat_id)
    chat.answer(pack, "And?", CHOICE, "claude-api", chat_id, people=True)
    assert "Ann" not in fake.prompts[1] and "Ann" in fake.prompts[2]


def test_a_wrong_answer_is_corrected_once(pack, model):
    fake = model(([SEARCH], "`Printer` does it [src/app/main.py:4-6]."), ([], GOOD))
    assert chat.answer(pack, "What?", CHOICE, "claude-api")["problems"] == []
    assert "Printer" in fake.prompts[1]
    model(([SEARCH], "`Printer` does it [src/app/main.py:4-6]."), ([], "`Printer` still does it [src/app/main.py:4-6]."))
    left = chat.answer(pack, "What?", CHOICE, "claude-api")
    assert left["problems"][0]["reason"] == "not in the cited lines: Printer" and "still" in left["text"]


def test_a_failed_or_worse_correction_keeps_the_first_answer(pack, model):
    first = "`Printer` does it [src/app/main.py:4-6]."
    model(([SEARCH], first), ([], writers.SessionLost("gone")))
    assert chat.answer(pack, "What?", CHOICE, "claude-api")["text"] == first
    model(([SEARCH], first), ([], "`A1` is [x/y.py:1].\n\n`B1` is [x/z.py:1]."))
    assert chat.answer(pack, "What?", CHOICE, "claude-api")["text"] == first


def test_an_answer_without_a_search_is_never_accepted(pack, model):
    fake = model(([], "It is a shop."), ([], "It is a shop."))
    with pytest.raises(writers.WriterFailed, match="without looking"):
        chat.answer(pack, "What is it?", CHOICE, "claude-api")
    assert "without a search" in fake.prompts[1] and chat.chats(pack) == []


def test_not_in_the_repository_is_a_result(pack, model):
    model(([SEARCH], "NOT IN REPOSITORY\nKhông có trong repo. Gần nhất: `Converter` [src/app/main.py:4-6]."))
    turn = chat.answer(pack, "Giá cổ phiếu?", CHOICE, "claude-api")
    assert turn["found"] is False and turn["problems"] == [] and turn["text"].startswith("Không có")


def test_a_secret_in_a_question_is_neither_sent_nor_stored(pack, model):
    from conftest import FAKE_AWS_KEY
    fake = model(([SEARCH], GOOD))
    turn = chat.answer(pack, f"Is {FAKE_AWS_KEY} used by jane.doe@corp-mail.io?", CHOICE, "claude-api")
    stored = json.dumps(chat.load(pack, turn["chat_id"]))
    assert FAKE_AWS_KEY not in fake.prompts[0] + stored and "jane.doe" not in fake.prompts[0] + stored


@pytest.mark.parametrize("question", ["", "  ", "x" * 4001])
def test_bad_questions_are_refused_before_a_model_is_asked(pack, model, question):
    model()
    with pytest.raises(ValueError, match="characters"):
        chat.answer(pack, question, CHOICE, "claude-api")


def test_a_stopped_model_stores_nothing(pack, model):
    model(([SEARCH], writers.WriterStopped("limit reached")))
    with pytest.raises(writers.WriterStopped):
        chat.answer(pack, "What?", CHOICE, "claude-api")
    assert chat.chats(pack) == []


# ---------- history and evaluation ----------

def test_chats_are_rated_and_deleted(pack, model):
    model(([SEARCH], GOOD), ([SEARCH], GOOD))
    a, b = (chat.answer(pack, q, CHOICE, "claude-api")["chat_id"] for q in ("One?", "Two?"))
    chat.rate(pack, a, 0, "wrong")
    assert chat.load(pack, a)["turns"][0]["rating"] == "wrong"
    for bad in (lambda: chat.rate(pack, a, 5, "right"), lambda: chat.rate(pack, a, 0, "good"),
                lambda: chat.load(pack, "../../x"), lambda: chat.delete(pack, "..")):
        with pytest.raises(ValueError):
            bad()
    chat.delete(pack, a)
    assert [c["id"] for c in chat.chats(pack)] == [b]
    chat.delete(pack)
    assert chat.chats(pack) == [] and not chat._folder(pack).exists()


def test_packs_with_the_same_name_do_not_share_chats(tmp_path):
    from ragpack.paths import beside_pack, data_dir
    assert beside_pack("chats", tmp_path / "a" / "p") != beside_pack("chats", tmp_path / "b" / "p")
    packs = data_dir() / "packs"
    assert beside_pack("chats", packs / "p.2.deleting") == beside_pack("chats", packs / "p") == data_dir() / "chats" / "p"


def test_a_bad_question_file_costs_nothing(pack, model, tmp_path):
    fake, file = model(), tmp_path / "q.json"
    for item in ({"question": " "}, {"question": "Q?", "evidence": [1]}):
        file.write_text(json.dumps([{"question": "Good?", "evidence": None}, item]), encoding="utf-8")
        with pytest.raises(ValueError):
            chat.evaluate(pack, "claude-api", CHOICE, file)
    assert fake.prompts == []


def test_a_follow_up_is_evaluated_with_its_chat(pack, model):
    fake = model(([SEARCH], GOOD), ([SEARCH], GOOD), ([SEARCH], GOOD))
    chat_id = chat.answer(pack, "What does it do?", CHOICE, "claude-api")["chat_id"]
    chat.answer(pack, "And who calls it?", CHOICE, "claude-api", chat_id)
    chat.rate(pack, chat_id, 1, "wrong")
    report = chat.evaluate(pack, "claude-api", CHOICE)
    assert "Earlier question: What does it do?" in fake.prompts[2] and "turns" not in report["items"][0]


def test_evaluation_asks_wrong_answers_and_a_file_again(pack, model, tmp_path):
    model(([SEARCH], GOOD))
    chat.rate(pack, chat.answer(pack, "Rated?", CHOICE, "claude-api")["chat_id"], 0, "wrong")
    file = tmp_path / "q.json"
    file.write_text(json.dumps([{"question": "Trap?", "trap": True}, {"question": "Where?", "evidence": ["src/app/main.py"]}]),
                    encoding="utf-8")

    class Each(Model):
        def ask(self, prompt):
            self.toolbox.call(*SEARCH)
            return writers.Answer("NOT IN REPOSITORY\nNo." if "Trap?" in prompt else GOOD, "m", {"input": 1, "output": 1})
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(agents, "session", lambda *a: Each().session(*a))
        report = chat.evaluate(pack, "claude-api", CHOICE, file)
    assert report["questions"] == 3 and report["failed"] == 0 and report["traps_recognised"] == [1, 1]
    assert report["source_found"] == [1, 1] and report["claims_confirmed"] == [2, 2]
    assert len(chat.chats(pack)) == 1  # nothing was stored
