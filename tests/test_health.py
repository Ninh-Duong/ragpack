"""The check at the start and its cleaned log, tested with the fake program of test_usage."""

import json
import threading
from pathlib import Path, PurePosixPath, PureWindowsPath

import pytest
from test_usage import ACCOUNT, agent  # noqa: F401 - a fixture

from ragpack import health, settings, writers

FIELDS = {"id", "name", "state", "default", "profile", "version", "usage", "step", "hint", "log", "exit_code", "time"}


def _only() -> dict:
    [check] = health.checks()
    assert set(check) == FIELDS and ACCOUNT not in json.dumps(check)
    return check


def test_ready(agent, tmp_path):  # noqa: F811
    folder = tmp_path / ".claude-work"
    folder.mkdir()
    settings.set_agent("claude-code", profile=str(folder), model="opus", effort="high")
    settings.set_value("writer", "claude-code")
    calls = agent(limits={"limits": [{"kind": "session", "percent": 1}]})
    c = _only()
    assert (c["state"], c["step"], c["hint"], c["log"], c["exit_code"]) == ("ready", "", "", [], None)
    assert (c["default"], c["profile"], c["version"], c["usage"]) == (True, ".claude-work", "2.1.0", "ok")
    assert [writers.arguments(writers.Choice(effort="high")), str(folder)] in calls()  # the options of a real run


def test_unreadable_usage_is_no_failure(agent):  # noqa: F811
    agent("no-usage")
    c = _only()
    assert (c["state"], c["usage"], c["default"]) == ("ready", "unknown", False)


def test_not_installed(monkeypatch):
    monkeypatch.setattr(writers, "_command", lambda: [])
    c = _only()
    assert (c["state"], c["step"]) == ("not-found", "program") and "Install" in c["hint"] and c["log"]


def test_program_that_does_not_start(tmp_path, monkeypatch):
    monkeypatch.setattr(writers, "_command", lambda: [str(tmp_path / "gone")])
    c = _only()
    assert (c["state"], c["step"]) == ("failed", "program") and str(tmp_path) not in json.dumps(c)


def test_signed_out(agent):  # noqa: F811
    agent("signed-out")
    c = _only()
    assert (c["state"], c["step"]) == ("not-configured", "sign-in") and "/login" in c["hint"]
    assert c["log"] == ["Failed step: sign-in", "Command: claude auth status", "Not signed in."]


def test_hanging(agent, monkeypatch):  # noqa: F811
    monkeypatch.setattr(writers, "CHECK_LIMIT", 1.0)
    agent("hang")
    c = _only()
    assert (c["state"], c["step"], c["exit_code"]) == ("failed", "version", None) and "in time" in c["hint"]


@pytest.mark.parametrize("mode, hint, code", [("old", "2.1.0 is not supported", 1), ("no-initialize", "Update Claude Code", 0),
                                              ("exits", "Update Claude Code", 3), ("broken", "Update Claude Code", 7)])
def test_unsupported_version(agent, mode, hint, code):  # noqa: F811
    agent(mode, noise=f"{Path.home() / 'x'} for {ACCOUNT}")
    c = _only()
    assert (c["state"], c["step"], c["exit_code"]) == ("failed", "version", code) and hint in c["hint"]
    assert f"Exit code: {code}" in c["log"] and str(Path.home()) not in "\n".join(c["log"])
    if mode == "old":
        assert "error: unknown option '--effort' ~" in "\n".join(c["log"])


def test_vanished_profile(agent, tmp_path):  # noqa: F811
    folder = tmp_path / ".claude-old"
    folder.mkdir()
    settings.set_agent("claude-code", profile=str(folder))
    folder.rmdir()
    calls = agent()
    c = _only()
    assert (c["state"], c["step"], c["profile"]) == ("not-configured", "profile", ".claude-old")
    assert calls() == [[["--version"], None]]  # nothing ran with another account


@pytest.mark.parametrize("model, state", [("missing", "not-configured"), ("opus", "ready"), ("sonnet[1m]", "ready"),
                                          ("claude-new-9", "ready"), ("", "ready")])
def test_default_model(agent, model, state):  # noqa: F811
    settings.set_agent("claude-code", model=model)
    agent()
    c = _only()
    assert c["state"] == state and c["step"] == ("model" if state != "ready" else "")
    assert ("Choose another model" in c["hint"]) == (state != "ready")


def test_model_is_not_judged_without_a_list(agent):  # noqa: F811
    settings.set_agent("claude-code", model="missing")
    agent(models=[])
    assert _only()["state"] == "ready"


def test_own_model_is_checked_only_as_default(agent):  # noqa: F811
    agent()
    settings.set_value("writer", "own-model")
    seen = []
    result = health.checks(lambda check: seen.append((check["id"], threading.current_thread())))
    assert [c["id"] for c in result] == ["claude-code", "own-model"] and set(result[1]) == FIELDS
    assert result[1]["default"] and result[1]["state"] == "not-configured" and result[1]["hint"]
    assert sorted(i for i, _ in seen) == ["claude-code", "own-model"]
    assert {thread for _, thread in seen} == {threading.current_thread()}


# --- cleaning ---

C, USERS, HOME, MNT = "C:", "Users", "home", "/mnt/"  # joined below, so that no tracked file holds a local path


@pytest.mark.parametrize("home, windows, spellings", [
    (PureWindowsPath(C + "/", USERS, "Some One"), True,
     [f"{C}\\{USERS}\\Some One\\a", f"{C.lower()}/{USERS.lower()}/some one/a", f"{C}\\\\{USERS}\\\\Some One\\\\a",
      f"/c/{USERS}/Some One/a",
      f"{MNT}c/{USERS}/Some One/a", f"file:///{C}/{USERS}/Some One/a", f"C--{USERS}-Some One-a", "\\\\" + "host\\Some One\\a"]),
    (PurePosixPath("/", HOME, "someone"), False,
     [f"/{HOME}/someone/a", f"/{HOME}/someone", f"-{HOME}-someone-a", "/srv/someone/a"]),
])
def test_home_folder_is_hidden_in_every_spelling(monkeypatch, home, windows, spellings):
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.setattr(writers, "WINDOWS", windows)
    for text in spellings:
        cleaned = "\n".join(health.clean(f"cannot open {text} now"))
        assert home.name.lower() not in cleaned.lower(), text
        assert cleaned.startswith("cannot open") and cleaned.endswith("now")


@pytest.mark.parametrize("secret", [
    ACCOUNT, "person%40example.invalid", "per\x1b[31mson@example.invalid", "Bearer abc.def", "sk-short-1",
    "0f8fad5b-d9cb-469f-a165-70867728950e", "AbCdEfGh" * 5, "a1" * 12, "password=" + "hunter2hunter2",
])
def test_private_values_are_hidden(secret):
    cleaned = "\n".join(health.clean(f"first\nvalue {secret} end\nlast"))
    assert secret not in cleaned and "example.invalid" not in cleaned
    assert cleaned.startswith("first") and cleaned.endswith("last")


def test_log_is_limited():
    assert len(health.clean("line\n" * 500)) == 100
    assert len(health._log("version", ["-p"], "x", "line\n" * 500)) > 100 >= len(
        health._Failed("version", "failed", "", health._log("version", ["-p"], "x", "line\n" * 500)).found["log"])
    [line] = health.clean("word " * 10_000)
    assert len(line) <= 300
    assert health.clean("x " * 990 + "person@" + "example.invalid" * 5)[0].count("person") == 0


def test_ordinary_text_stays_readable():
    text = "error: unknown option '--effort' (Did you mean --agents?)"
    assert health.clean(text) == [text]
