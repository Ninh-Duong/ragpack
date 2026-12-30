"""Feature 009: write runs with a chosen writer, events, stop rules, context, writer per document (format 1.4)."""

import json
import subprocess
import sys
import threading
import time

import pytest

from ragpack import cli, freshness, index, jsonio, llm, settings, writers
from ragpack import pack as pk
from ragpack.paths import pack_dir_for

GOOD = "## About\n\nIt runs with make [Makefile:4-5]."
BAD = "Wrong secret-words [Makefile:1-999]."
CONCEPTS = json.dumps({
    "concepts": [{"name": "Runner", "purpose": "Runs the converter.", "files": ["src/app/main.py:4-6"]},
                 {"name": "Helper", "purpose": "Doubles a value.", "files": ["src/app/util.py:1-2"]}],
    "relations": [{"from": "Runner", "to": "Helper", "verb": "starts"}], "reading_order": ["Runner", "Helper"]})
CLAUDE = {"kind": "agent", "name": "claude-code", "model": "test-model"}


@pytest.fixture
def pack(sample_repo):
    pk.scan(sample_repo, "quick")
    return pack_dir_for(sample_repo)


@pytest.fixture
def agent(monkeypatch):
    """Claude Code replaced by agent.reply(doc_id, prompt); agent.state is what the state check reports.

    agent.prompts holds every prompt and agent.sessions one (choice, prompts) per session. With agent.lost a second
    ask finds the session gone. agent.tokens(n) are the tokens of a session after n prompts."""
    class Agent:
        state, hint, lost = "ready", "", False
        reply = staticmethod(lambda doc_id, prompt: GOOD)
        tokens = staticmethod(lambda asked: None)

    fake = Agent()
    fake.checks, fake.prompts, fake.sessions = [], [], []

    def state(writer_id, choice=None):
        fake.checks.append((writer_id, threading.current_thread() is threading.main_thread()))
        return {"id": writer_id, "name": writer_id, "state": fake.state, "hint": fake.hint}

    class ClaudeCode:
        def __init__(self, choice, on_step=None):
            self.asked, self.on_step = [], on_step
            fake.sessions.append((choice, self.asked))

        def __enter__(self):
            return self

        def __exit__(self, *error):
            return None

        def ask(self, prompt):
            if self.asked and fake.lost:
                raise writers.SessionLost("Claude Code ended the session.")
            self.asked.append(prompt)
            fake.prompts.append(prompt)
            self.on_step("sent")
            doc_id = self.asked[0].split('Write the "')[1].split('"')[0]
            text = fake.reply(doc_id, prompt)
            text = CONCEPTS if (doc_id, text) == ("concepts", GOOD) else text  # its good answer is JSON
            self.on_step("receiving")
            return writers.Answer(text, "test-model", fake.tokens(len(self.asked)))

    monkeypatch.setattr(writers, "state", state)
    monkeypatch.setattr(writers, "ClaudeCode", ClaudeCode)
    return fake


def _status(pack):
    return {d["id"]: d["status"] for d in pk.load_manifest(pack)["documents"]}


def _todo(pack):
    return [k for k, v in _status(pack).items() if v in ("pending", "stale")]


def _run(pack, **kw):
    events = []
    return llm.generate(pack, "claude-code", on_event=events.append, **kw), events


def _lines(capsys):
    """JSON lines without the progress events, which test_progress.py covers."""
    lines = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines()]
    return [x for x in lines if x.get("event") != "progress"]


# ---------- events and stop rules ----------

def test_events_count_every_document(pack, agent):
    todo, threads = _todo(pack), set()
    events = []
    results = llm.generate(pack, "claude-code", on_event=lambda e: (events.append(e), threads.add(threading.get_ident())))
    assert [r["doc_id"] for r in results] == todo and {r["status"] for r in results} == {"written"}
    assert threads == {threading.get_ident()}
    ends = [e for e in events if e["status"] != "running"]
    assert [e["done"] for e in ends] == list(range(1, len(todo) + 1))
    assert all(set(e) == {"event", "doc_id", "status", "done", "total"} and e["total"] == len(todo) for e in events)
    for doc_id in todo:
        assert [e["status"] for e in events if e["doc_id"] == doc_id] == ["running", "written"]


@pytest.mark.parametrize("provider, most", [("claude-code", 3), ("ollama", 1)])
def test_workers(pack, agent, monkeypatch, provider, most):
    lock, now = threading.Lock(), {"n": 0, "max": 0}

    def slow(*a, **k):
        with lock:
            now["n"] += 1
            now["max"] = max(now["max"], now["n"])
        time.sleep(0.2)
        with lock:
            now["n"] -= 1
        return GOOD

    agent.reply = slow
    monkeypatch.setattr(llm, "complete", slow)
    assert len(_todo(pack)) > 3
    llm.generate(pack, provider)
    assert now["max"] == most


def test_stop_skips_the_rest_and_lets_running_documents_finish(pack, agent):
    todo = [i for i in _todo(pack) if pk.write_stage(i) == 2]  # one stage, so three run at once
    stopped = threading.Event()

    def reply(doc_id, prompt):
        if doc_id == todo[1]:
            stopped.set()
            raise writers.WriterStopped("usage limit reached")
        stopped.wait(5)
        time.sleep(0.2)
        return GOOD

    agent.reply = reply
    results, events = _run(pack, docs=todo)
    status = {r["doc_id"]: r["status"] for r in results}
    assert [status[d] for d in todo[:3]] == ["written", "skipped", "written"]
    assert {status[d] for d in todo[3:]} == {"skipped"}
    assert all(r["error"] == "usage limit reached" for r in results if r["status"] == "skipped")
    assert [e["doc_id"] for e in events if e["status"] == "running"] == todo[:3]
    assert events[-1]["done"] == len(todo)
    assert [d for d in _todo(pack) if d in todo] == [d for d in todo if status[d] == "skipped"]


@pytest.mark.parametrize("error, shown", [
    (writers.WriterFailed("no answer for 120 s"), "no answer for 120 s"),
    (TimeoutError("timed out"), "timed out"),
    (FileNotFoundError(2, "No such file", "private/place.py"), "No such file"),
])
def test_one_document_fails_and_the_run_goes_on(pack, agent, error, shown):
    first = _todo(pack)[0]

    def reply(doc_id, prompt):
        if doc_id == first:
            raise error
        return GOOD

    agent.reply = reply
    results, _ = _run(pack)
    assert (results[0]["status"], results[0]["error"]) == ("failed", shown)
    assert all(r["status"] == "written" for r in results[1:]) and _todo(pack) == [first]


def test_unexpected_error_stops_without_showing_its_text(pack, monkeypatch):
    monkeypatch.setattr(llm, "complete", lambda *a, **k: {}["repository text"])
    results = llm.generate(pack, "ollama")
    results.sort(key=lambda r: pk.write_stage(r["doc_id"]))
    assert [r["status"] for r in results] == ["failed"] + ["skipped"] * (len(results) - 1)
    assert {r["error"] for r in results} == {"KeyError"}


def test_bad_citations_twice_and_empty_answers_fail(pack, agent):
    first, second = _todo(pack)[:2]

    def reply(doc_id, prompt):
        if doc_id == second:
            raise writers.WriterFailed("Claude Code returned an empty answer.")
        return BAD if doc_id == first else GOOD

    agent.reply = reply
    results, events = _run(pack)
    assert [r["status"] for r in results[:2]] == ["failed", "failed"]
    assert results[0]["citation_errors"] and "empty answer" in results[1]["error"]
    assert [len(asked) for _, asked in agent.sessions if f'Write the "{first}"' in asked[0]] == [2]
    assert "secret-words" not in json.dumps(events) and "999" not in json.dumps(events)


# ---------- one run per pack ----------

def test_second_run_is_refused_and_manifest_lock_stays_free(pack, agent, capsys):
    with jsonio.locked(pack / "write-run"):
        start = time.monotonic()
        with pytest.raises(ValueError, match="another run"):
            llm.generate(pack, "claude-code")
        assert cli.main(["generate", str(pack), "--writer", "claude-code", "--json"]) == 1
        assert time.monotonic() - start < 5
        assert "another run" in json.loads(capsys.readouterr().out)["error"]
        assert pk.write_doc(pack, "overview", "Overview", GOOD)["ok"]
    assert agent.prompts == []
    assert all(r["ok"] for r in llm.generate(pack, "claude-code"))


def test_lock_is_released_when_its_process_is_killed(tmp_path):
    target = tmp_path / "write-run"
    code = ("import sys, time; from pathlib import Path; from ragpack import jsonio\n"
            "with jsonio.locked(Path(sys.argv[1])):\n    print('held', flush=True); time.sleep(60)")
    proc = subprocess.Popen([sys.executable, "-c", code, str(target)], stdout=subprocess.PIPE, text=True)
    try:
        assert proc.stdout.readline().strip() == "held"
        with pytest.raises(jsonio.LockedError), jsonio.locked(target, timeout=0):
            pass
    finally:
        proc.kill()
        proc.wait()
        proc.stdout.close()
    with jsonio.locked(target, timeout=2):
        pass


def test_ctrl_c_ends_without_waiting_for_workers(pack, agent, monkeypatch):
    release, ended = threading.Event(), []
    agent.reply = lambda doc_id, prompt: release.wait(30) and GOOD

    seen = []

    def interrupt_on_second_event(data):
        seen.append(data)
        if len(seen) == 2:
            raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_emit", interrupt_on_second_event)
    monkeypatch.setattr(cli, "_end_process", lambda: ended.append(True))
    start = time.monotonic()
    try:
        with pytest.raises(KeyboardInterrupt):
            cli.main(["generate", str(pack), "--writer", "claude-code", "--progress"])
        assert ended == [True] and time.monotonic() - start < 10
    finally:
        release.set()


# ---------- command line ----------

def test_scan_with_claude_code_streams_events_then_the_summary(sample_repo, agent, capsys):
    settings.set_value("writer", "claude-code")
    assert cli.main(["scan", str(sample_repo), "--profile", "quick", "--json", "--progress"]) == 0
    lines = _lines(capsys)
    at = next(i for i, x in enumerate(lines) if x.get("stage") == "write docs")
    summary = lines[-1]
    assert lines[at]["status"] == "running" and lines[at]["pack"] == summary["pack"]
    assert lines[at]["total"] == len(summary["documents"]) and "elapsed" in lines[at]
    assert all(x["event"] == "document" for x in lines[at + 1:-1])
    assert not any("event" in x for x in lines[:at])
    assert [p["doc_id"] for p in summary["pending"]] == ["modules/tests"]  # not selected by default
    assert {d["status"] for d in summary["documents"]} == {"written"}
    assert agent.checks == [("claude-code", True)]  # once, from the main thread


def test_scan_with_a_writer_that_is_not_ready(sample_repo, agent, capsys):
    agent.state, agent.hint = "not-configured", "Sign in first"
    args = ["scan", str(sample_repo), "--profile", "quick", "--json", "--progress", "--writer", "claude-code"]
    assert cli.main(args) == 0
    lines = _lines(capsys)
    events = [x for x in lines if "event" in x]
    assert events and {(e["status"], e["error"]) for e in events} == {("skipped", "Sign in first")}
    assert events[-1]["done"] == events[-1]["total"] == len(lines[-1]["pending"]) - 1  # modules/tests is not selected
    assert agent.prompts == []


def test_scan_is_refused_while_documents_are_written(sample_repo, pack, agent, capsys):
    before = (pack / "manifest.json").read_bytes()
    with jsonio.locked(pack / "write-run"):
        assert cli.main(["scan", str(sample_repo), "--profile", "quick", "--json", "--writer", "claude-code"]) == 1
    assert "another run" in json.loads(capsys.readouterr().out)["error"]
    assert (pack / "manifest.json").read_bytes() == before and agent.prompts == []


def test_index_does_not_cite_diagram_labels(pack):
    body = "Run it with make [README.md:1-1].\n\n```mermaid\ngraph TD\n  A[Makefile] --> B[Run]\n```"
    assert pk.write_doc(pack, "ops", "Ops", body)["ok"]
    index.build(pack)
    chunks = [json.loads(line) for line in (pack / "chunks.jsonl").read_text(encoding="utf-8").splitlines()]
    cites = {c for chunk in chunks if chunk["doc"] == "ops" for c in chunk["citations"]}
    assert cites == {"README.md:1-1"}


def test_writer_resolution_in_scan(sample_repo, agent, monkeypatch, capsys):
    own = []
    monkeypatch.setattr(llm, "complete", lambda *a, **k: own.append(a) or BAD)

    def scan(*extra):
        own.clear()
        agent.prompts.clear()
        assert cli.main(["scan", str(sample_repo), "--profile", "quick", "--json", *extra]) == 0
        capsys.readouterr()
        return bool(own), bool(agent.prompts)

    agent.reply = lambda *a: BAD  # documents stay pending
    assert scan() == (False, False)  # nothing chosen, no provider
    settings.set_value("provider", "ollama")
    assert scan() == (True, False)  # nothing chosen: the configured own model, as before
    settings.set_value("writer", "claude-code")
    assert scan() == (False, True)
    assert scan("--writer", "own-model") == (True, False)
    assert scan("--writer", "claude-code", "--no-generate") == (False, False)
    settings.set_value("writer", "none")
    assert scan() == (False, False)


def test_generate_progress_and_plain_output(pack, agent, capsys):
    first = _todo(pack)[0]
    agent.reply = lambda doc_id, prompt: BAD if doc_id == first else GOOD
    assert cli.main(["generate", str(pack), "--writer", "claude-code", "--json", "--progress"]) == 0
    lines = _lines(capsys)
    assert list(lines[-1]) == ["documents"] and all(x["event"] == "document" for x in lines[:-1])
    assert cli.main(["generate", str(pack), "--writer", "claude-code", "--json"]) == 0
    assert [r["doc_id"] for r in json.loads(capsys.readouterr().out)] == [first]


def test_generate_refuses_unusable_writers(pack, agent, capsys):
    agent.state, agent.hint = "not-found", "Install it"
    for args, text in ((["--writer", "claude-code"], "Install it"), (["--writer", "none"], "no writer chosen"),
                       (["--writer", "claude-code", "--model", "x"], "need --writer own-model")):
        assert cli.main(["generate", str(pack), "--json", *args]) == 1
        assert text in json.loads(capsys.readouterr().out)["error"]
    assert agent.prompts == []


def test_own_model_flags_win_over_the_saved_writer(pack, agent, monkeypatch, capsys):
    settings.set_value("writer", "claude-code")
    seen = []
    monkeypatch.setattr(llm, "complete", lambda p, provider, model=None, **k: seen.append((provider, model)) or GOOD)
    assert cli.main(["generate", str(pack), "--provider", "ollama", "--model", "m", "--json"]) == 0
    assert set(seen) == {("ollama", "m")} and agent.prompts == []


def test_index_is_rebuilt_once_when_something_was_written(pack, agent, monkeypatch):
    built = []
    monkeypatch.setattr(index, "build", lambda pack, **k: built.append(pack))
    todo = sorted(_todo(pack), key=pk.write_stage)

    def stop_after_first(doc_id, prompt):
        if doc_id != todo[0]:
            raise writers.WriterStopped("limit")
        return GOOD

    agent.reply = stop_after_first
    assert cli.main(["generate", str(pack), "--writer", "claude-code"]) == 0 and len(built) == 1
    agent.reply = lambda *a: BAD
    assert cli.main(["generate", str(pack), "--writer", "claude-code"]) == 0 and len(built) == 1


def test_writers_command_and_setting(monkeypatch, capsys):
    rows = [{"id": "claude-code", "name": "Claude Code", "state": "not-found", "hint": "Install it"}]
    monkeypatch.setattr(writers, "states", lambda: rows)
    assert cli.main(["writers", "--json"]) == 0 and json.loads(capsys.readouterr().out) == rows
    assert cli.main(["writers"]) == 0 and "Install it" in capsys.readouterr().out
    assert settings.load()["writer"] == "" and tuple(writers.WRITERS) == settings.WRITERS
    assert settings.set_value("writer", "none")["writer"] == "none"
    with pytest.raises(ValueError, match="one of claude-code, none, own-model"):
        settings.set_value("writer", "gpt")


# ---------- context ----------

def _repo_files(sample_repo, files):
    for name, text in files.items():
        (sample_repo / name).write_text(text, encoding="utf-8")
    subprocess.run(["git", "-C", str(sample_repo), "add", "-A"], check=True, capture_output=True)
    pk.scan(sample_repo, "quick")
    return pack_dir_for(sample_repo)


def test_context_goes_on_after_a_file_that_does_not_fit(sample_repo):
    pack = _repo_files(sample_repo, {"a.txt": "a" * 600, "b.txt": "b" * 900, "c.txt": "c" * 100})
    text = llm._context(pack, ["a.txt", "b.txt", "c.txt"], total=1000, per_file=950)
    assert "### a.txt" in text and "### c.txt" in text and "### b.txt" not in text
    assert text.endswith("left out for lack of space (do not cite them): b.txt.")


def test_context_reads_past_400_lines_and_names_cut_files(sample_repo):
    pack = _repo_files(sample_repo, {"long.txt": "".join(f"line {i}\n" for i in range(1, 1001))})
    full = llm._context(pack, ["long.txt"], 400_000, 40_000)
    assert "\n1000: line 1000" in full and "in part" not in full
    assert "\n401: line 401\n" in full and full.count(": line 401\n") == 1
    cut = llm._context(pack, ["long.txt"])
    assert "shown only in part: long.txt (up to line " in cut and "of 1000)" in cut


def test_context_size_depends_on_the_writer(pack, agent, monkeypatch):
    sizes = []
    monkeypatch.setattr(llm, "_context", lambda pack, paths, *size: sizes.append(size) or "")
    monkeypatch.setattr(llm, "complete", lambda *a, **k: BAD)
    llm.generate(pack, "ollama")
    assert set(sizes) == {(60_000, 8_000)}
    sizes.clear()
    llm.generate(pack, "claude-code")
    assert set(sizes) == {(400_000, 40_000)}


# ---------- writer per document (format 1.4) ----------

def _entry(pack, doc_id):
    return next(d for d in pk.load_manifest(pack)["documents"] if d["id"] == doc_id)


def test_writer_is_stored_and_kept_on_rescan(sample_repo, pack, agent):
    llm.generate(pack, "claude-code")
    pk.write_doc(pack, "usage", "Usage", GOOD)
    (sample_repo / "Makefile").write_text("changed:\n\techo\n", encoding="utf-8")
    pk.scan(sample_repo, "quick")
    manifest = pk.load_manifest(pack)
    assert manifest["pack_format_version"] == pk.PACK_FORMAT_VERSION and manifest["writer"] == CLAUDE
    assert _entry(pack, "overview")["status"] == "stale" and _entry(pack, "overview")["writer"] == CLAUDE
    assert pk.read_document(pk.doc_path(pack, "overview"))[0]["writer"] == CLAUDE
    assert _entry(pack, "usage")["writer"] == {"kind": "agent"}


def test_writer_of_a_document_written_during_a_scan(sample_repo, pack, monkeypatch):
    real = pk._write_fixed_docs

    def write_meanwhile(*args):
        assert pk.write_doc(pack, "overview", "Overview", GOOD, CLAUDE)["ok"]
        real(*args)

    monkeypatch.setattr(pk, "_write_fixed_docs", write_meanwhile)
    pk.scan(sample_repo, "quick")
    assert _entry(pack, "overview")["status"] == "written" and _entry(pack, "overview")["writer"] == CLAUDE


def test_packs_without_writer_still_load_and_rescan(sample_repo, pack):
    pk.write_doc(pack, "overview", "Overview", GOOD)

    def older(manifest):
        manifest["pack_format_version"] = "1.3"
        for d in manifest["documents"]:
            d.pop("writer", None)
        return manifest

    jsonio.update_json(pack / "manifest.json", older)
    assert pk.summary(pack)["pending"] and freshness.report(pack)["ok"]
    pk.scan(sample_repo, "quick")
    entry = _entry(pack, "overview")
    assert entry["status"] == "written" and "writer" not in entry


# ---------- Mermaid labels are not citations ----------

DIAGRAM = '```mermaid\nflowchart LR\n  A["scripts/run.ps1"] --> B[Makefile]\n```'


def test_mermaid_labels_are_not_citations(pack):
    body = f"## Flow\n\nIt runs with make [README.md:5].\n\n{DIAGRAM}\n\nAfter [README.md:1]."
    labeled, cites, errors, inferred = pk.check_citations(body, pk.line_counts(pack))
    assert (labeled, cites, errors, inferred) == (body, ["README.md:1", "README.md:5"], [], 0)
    assert pk.write_doc(pack, "overview", "Overview", body)["ok"]
    assert freshness.report(pack)["broken_citations"] == []


def test_citations_around_and_in_other_fences_are_still_checked(pack):
    counts = pk.line_counts(pack)
    assert len(pk.check_citations(f"{DIAGRAM}\n\nText [no/such.py].", counts)[2]) == 1
    assert len(pk.check_citations("```text\n[no/such.py]\n```", counts)[2]) == 1


def test_end_process_does_not_wait_for_worker_threads():
    code = ("import time; from concurrent.futures import ThreadPoolExecutor; from ragpack import cli\n"
            "ThreadPoolExecutor(1).submit(time.sleep, 60); cli._end_process(); time.sleep(60)")
    assert subprocess.run([sys.executable, "-c", code], timeout=30).returncode != 0
