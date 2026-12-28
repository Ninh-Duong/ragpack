"""Feature 013: percentage and progress events of scan and write runs."""
# ruff: noqa: F811 - tests take the imported fixtures by name

import json
import subprocess
import threading
import time

import pytest
from conftest import FAKE_AWS_KEY
from test_write_run import BAD, GOOD, agent, pack  # noqa: F401 - fixtures

from ragpack import cli, index, llm, progress, security, writers
from ragpack import pack as pk
from ragpack.progress import Progress


def _progress(lines):
    return [x for x in lines if x.get("event") == "progress"]


def _run(capsys, *args):
    code = cli.main([*args, "--progress"])
    lines = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines()]
    return code, lines, _progress(lines)


def _check(events, success=True):
    percent = [e["percent"] for e in events]
    assert percent == sorted(percent) and all(type(p) is int and 0 <= p <= 100 for p in percent)
    assert percent.count(100) == (1 if success else 0) and (not success or percent[-1] == 100)
    assert all(set(e) == {"event", "stage", "item", "step", "done", "total", "percent"} for e in events)


# ---------- the class ----------

def test_without_emit_nothing_happens():
    p = Progress()
    p.scan("files", "ok")
    p.write("overview", "written")
    p.index(1, 2)
    p.finish()


def test_scan_shares(monkeypatch):
    monkeypatch.setattr(progress, "INTERVAL", 0)
    events = []
    p = Progress(events.append, documents=False, scan=True)
    p.check_count = 2
    p.scan("files", "reading", 1, 4)
    p.scan("files", "ok", 4, 4)
    p.scan("gitleaks", "running")
    p.scan("gitleaks", "skipped")
    p.scan("osv-scanner", "reused")
    p.scan("vectors", "running", 1, 2)
    p.scan("vectors", "ok")
    p.finish()
    assert [e["percent"] for e in events] == [10, 40, 40, 55, 70, 85, 99, 100]
    assert (events[-1]["stage"], events[-1]["item"], events[-1]["step"]) == ("scan", "vectors", "ok")


@pytest.mark.parametrize("scan, start", [(True, 30), (False, 0)])
def test_write_and_index_ranges(scan, start):
    events = []
    p = Progress(events.append, documents=True, scan=scan)
    if scan:
        p.check_count = 3
        for item in ("files", "gitleaks", "osv-scanner", "semgrep", "vectors"):
            p.scan(item, "ok")
        assert events[-1]["percent"] == 30
        events.clear()
    p.document_count = 1
    for step in ("preparing", "sent", "receiving", "checking", "correcting", "sent", "receiving", "checking", "written"):
        p.write("ops", step)
    size = 97 - start
    at = [int(round(start + size * part, 6)) for part in (0, 0.1, 0.2, 0.8, 0.8, 0.8, 0.8, 0.8, 1)]
    assert [e["percent"] for e in events] == at and at[-1] == 97
    p.index(1, 3)
    p.index(3, 3)
    p.finish()
    _check(events)
    assert events[-1]["stage"] == "index"


def test_counted_events_are_limited_and_others_are_not(monkeypatch):
    clock, events = [100.0], []
    monkeypatch.setattr(progress.time, "monotonic", lambda: clock[0])
    p = Progress(events.append)
    p.check_count = 1
    for i in range(1000):  # two seconds of work
        p.scan("files", "reading", i, 1000)
        clock[0] += 0.002
    assert 9 <= len(events) <= 11
    p.scan("gitleaks", "running")
    p.scan("gitleaks", "ok")
    p.scan("files", "ok", 1000, 1000)
    assert [e["step"] for e in events[-3:]] == ["running", "ok", "ok"] and events[-1]["percent"] == 70


def test_nothing_is_sent_after_the_end():
    events = []
    p = Progress(events.append)
    p.finish()
    p.finish()
    p.scan("files", "reading", 1, 2)
    assert len(events) == 1


def test_lines_of_many_threads_never_mix(capfd):
    p = Progress(cli._emit, documents=True, scan=False)
    p.document_count = 8

    def work(n):
        for _ in range(50):
            p.write(f"modules/{n}", "sent")
            cli._emit({"event": "document", "doc_id": "x" * 200})
        p.write(f"modules/{n}", "written")

    threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lines = [json.loads(line) for line in capfd.readouterr().out.splitlines()]
    percent = [e["percent"] for e in _progress(lines)]
    assert len(lines) == 8 * 101 and percent == sorted(percent) and percent[-1] == 97


# ---------- real runs ----------

def test_scan_only(sample_repo, capsys):
    code, lines, events = _run(capsys, "scan", str(sample_repo), "--no-generate")
    _check(events)
    assert code == 0 and {e["stage"] for e in events} == {"scan"} and "pack" in lines[-1]
    steps = {(e["item"], e["step"]) for e in events}
    assert {("files", "ok"), ("gitleaks", "skipped"), ("osv-scanner", "skipped"), ("semgrep", "skipped")} <= steps
    assert next(e for e in events if e["item"] == "files" and e["step"] == "ok")["total"] == 10
    assert [x["stage"] for x in lines if "elapsed" in x] == ["list", "security", "redact", "codemap", "index", "done"]


def test_scan_checks_report_what_they_did(sample_repo, monkeypatch):
    def failing(exe, repo, timeout, **kw):
        raise RuntimeError("exit 1: private text")

    monkeypatch.setattr(security, "tool_path", lambda name: name)
    monkeypatch.setattr(security, "osv_key", lambda repo: "same")
    monkeypatch.setattr(security, "RUNNERS", {"gitleaks": lambda *a, **k: [], "osv-scanner": lambda *a, **k: [],
                                              "semgrep": failing})
    seen = []
    for _ in range(2):
        events = []
        pk.scan(sample_repo, "standard", progress=Progress(events.append))
        seen.append([(e["item"], e["step"]) for e in events if e["item"] not in ("files", "vectors")])
        assert events[-1]["percent"] == 99 and "private" not in json.dumps(events)
    assert seen[0] == [("gitleaks", "running"), ("gitleaks", "ok"), ("osv-scanner", "running"), ("osv-scanner", "ok"),
                       ("semgrep", "running"), ("semgrep", "skipped")]
    assert seen[1][0] == ("osv-scanner", "reused")


def test_scan_without_time_left_still_ends(sample_repo, monkeypatch):
    monkeypatch.setitem(pk.profiles.PROFILES["quick"], "budget_seconds", 0)
    events = []
    p = Progress(events.append)
    pk.scan(sample_repo, "quick", progress=p)
    p.finish()
    _check(events)
    assert events[-2]["percent"] == 99 and (events[-2]["item"], events[-2]["step"]) == ("vectors", "skipped")


def test_vectors_are_counted(sample_repo, monkeypatch):
    import numpy as np
    monkeypatch.setattr(index, "embed", lambda texts: np.ones((len(texts), 2), dtype="float32"))
    monkeypatch.setattr(index, "BATCH", 2)
    seen = []
    pk.scan(sample_repo, "quick")
    (pk.pack_dir_for(sample_repo) / "vectors.npy").unlink()
    index.build(pk.pack_dir_for(sample_repo), on_vectors=lambda *a: seen.append(a))
    total = seen[0][1]
    assert seen == [(i, total) for i in range(0, total, 2)] and total > 2


def test_scan_with_documents_holds_no_content(sample_repo, agent, capsys):
    code, lines, events = _run(capsys, "scan", str(sample_repo), "--profile", "quick", "--writer", "claude-code")
    _check(events)
    assert code == 0 and [e["stage"] for e in events] == sorted((e["stage"] for e in events),
                                                               key=["scan", "write", "index"].index)
    assert next(e for e in events if e["step"] == "preparing")["percent"] == 30
    for doc in lines[-1]["documents"]:
        steps = [e["step"] for e in events if e["item"] == doc["doc_id"]]
        assert steps == ["preparing", "sent", "receiving", "checking", "written"]
    prepared = next(e for e in events if (e["item"], e["step"]) == ("modules/src-app", "preparing"))
    assert (prepared["done"], prepared["total"]) == (3, 3)
    text = json.dumps(events)
    for private in (FAKE_AWS_KEY, "REGION", "Converts images", "runs with make", "documenting", str(sample_repo.name),
                    sample_repo.as_posix()):
        assert private not in text


def test_generate_with_a_failed_document(pack, agent, capsys):
    agent.reply = lambda doc_id, prompt: BAD if doc_id == "usage" else GOOD
    code, lines, events = _run(capsys, "generate", str(pack), "--writer", "claude-code")
    _check(events)
    assert code == 0 and list(lines[-1]) == ["documents"] and events[0]["percent"] == 0
    assert [e["step"] for e in events if e["item"] == "usage"] == [
        "preparing", "sent", "receiving", "checking", "correcting", "sent", "receiving", "checking", "failed"]


def test_skipped_documents_are_finished_work(pack, agent, capsys):
    def stop(doc_id, prompt):
        raise writers.WriterStopped("limit")

    agent.reply = stop
    code, lines, events = _run(capsys, "generate", str(pack), "--writer", "claude-code")
    _check(events)
    assert code == 0 and events[-2]["percent"] == 97 and {d["status"] for d in lines[-1]["documents"]} == {"skipped"}


def test_a_writer_that_is_not_ready_ends_the_scan(sample_repo, agent, capsys):
    agent.state = "not-configured"
    code, _, events = _run(capsys, "scan", str(sample_repo), "--profile", "quick", "--writer", "claude-code")
    _check(events)
    assert code == 0 and {e["step"] for e in events if e["stage"] == "write"} == {"skipped"}


def test_nothing_to_write(sample_repo, agent, capsys):
    code, lines, events = _run(capsys, "scan", str(sample_repo), "--profile", "quick", "--writer", "claude-code", "--docs", "")
    _check(events)
    assert code == 0 and events[-2]["percent"] == 30 and lines[-1]["documents"] == []
    _, _, events = _run(capsys, "generate", str(lines[-1]["pack"]), "--writer", "claude-code", "--docs", "")
    _check(events)
    assert len(events) == 1 and agent.prompts == []


def test_empty_repository(tmp_path, capsys):
    repo = tmp_path / "empty"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    code, _, events = _run(capsys, "scan", str(repo), "--profile", "quick", "--no-generate")
    _check(events)
    assert code == 0


def test_a_run_that_fails_never_reaches_100(sample_repo, agent, monkeypatch, capsys):
    def broken(*a, **k):
        raise OSError(28, "No space left")

    real = index.build
    monkeypatch.setattr(index, "build", broken)
    code, _, events = _run(capsys, "scan", str(sample_repo), "--profile", "quick", "--no-generate")
    _check(events, success=False)
    assert code == 2 and events

    # Only the index after the documents fails: scan and documents stay, and the summary says it.
    monkeypatch.setattr(index, "build", lambda pack, *a, **k: broken() if "on_vectors" in k else real(pack, *a, **k))
    code, lines, events = _run(capsys, "scan", str(sample_repo), "--profile", "quick", "--writer", "claude-code")
    _check(events, success=False)
    assert code == 0 and {d["status"] for d in lines[-1]["documents"]} == {"written"}
    assert lines[-1]["skipped_checks"][-1] == {"check": "index", "reason": "[Errno 28] No space left"}


def test_progress_does_not_slow_a_run_down():
    p = Progress(lambda event: None)
    start = time.monotonic()
    for i in range(100_000):
        p.scan("files", "reading", i, 100_000)
    assert time.monotonic() - start < 5


def test_library_calls_need_no_progress(pack, agent):
    assert all(r["ok"] for r in llm.generate(pack, "claude-code"))
