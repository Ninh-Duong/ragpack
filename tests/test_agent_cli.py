"""Feature 013: commands and flags for the agent, its account, model and effort."""
# ruff: noqa: F811 - tests take the imported fixtures by name

import json

import pytest
from test_write_run import GOOD, agent, pack  # noqa: F401 - fixtures

from ragpack import __version__, cli, health, settings, usage, writers

EMPTY = {"profile": "", "model": "", "effort": "low", "light": ""}


def _json(capsys, *args, code=0):
    assert cli.main([*args, "--json"]) == code
    return json.loads(capsys.readouterr().out)


@pytest.fixture
def account(tmp_path, monkeypatch):
    """A profile folder, and no accounts of the person who runs the tests."""
    monkeypatch.setattr(writers.Path, "home", lambda: tmp_path / "home")
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)
    folder = tmp_path / "home" / ".claude-work"
    folder.mkdir(parents=True)
    (folder / ".credentials.json").write_text("{}", encoding="utf-8")
    return str(folder.resolve())


# ---------- agents, usage, health ----------

def test_agents_lists_accounts_and_defaults_without_a_process(account, monkeypatch, capsys):
    monkeypatch.setattr(writers, "_process", None)
    r = _json(capsys, "agents")
    assert r["default"] == "" and len(r["agents"]) == 1
    a = r["agents"][0]
    assert set(a) == {"id", "name", "provider", "single_account", "profiles", "defaults"}
    assert (a["id"], a["name"], a["provider"], a["single_account"]) == ("claude-code", "Claude Code", "Anthropic", False)
    assert a["defaults"] == EMPTY and a["profiles"][0]["path"] == "" and a["profiles"][1]["path"] == account
    settings.set_value("writer", "claude-code")
    assert _json(capsys, "agents")["default"] == "claude-code"
    assert cli.main(["agents"]) == 0
    text = capsys.readouterr().out
    assert "Default: claude-code" in text and ".claude-work" in text


def test_every_agent_names_its_provider():
    assert set(cli.PROVIDERS) == set(writers.AGENTS)


def test_agents_set(account, capsys):
    saved = _json(capsys, "agents", "set", "claude-code", "--profile", account, "--model", "opus", "--effort", "high")
    assert saved == {"profile": account, "model": "opus", "effort": "high", "light": ""} == settings.agent("claude-code")
    assert _json(capsys, "agents", "set", "claude-code", "--profile", "") == {**saved, "profile": ""}
    assert _json(capsys, "agents", "set", "claude-code", "--light=sonnet") == {**saved, "profile": "", "light": "sonnet"}
    assert _json(capsys, "agents", "set", "claude-code", "--light=")["light"] == ""
    for args, text in ((["set", "gpt"], "gpt"), (["set"], "name the agent"), (["--effort", "low"], "agents set"),
                       (["set", "claude-code", "--effort", "ultra"], "effort"),
                       (["set", "claude-code", "--profile", "no-such-folder"], "profile")):
        assert text in _json(capsys, "agents", *args, code=1)["error"]
    assert settings.agent("claude-code") == {**saved, "profile": ""}


def test_usage_reads_the_saved_or_the_given_profile(account, monkeypatch, capsys):
    asked = []

    def read(agent_id, profile=""):
        asked.append((agent_id, profile))
        return {"id": agent_id, "profile": profile, "state": "ok", "hint": "", "read_at": "2026-12-28T00:00:00+00:00",
                "limits": [{"name": "Session", "left": 40, "resets_at": None}, {"name": "Week", "left": None, "resets_at": None}],
                "models": [{"id": "opus", "name": "Opus", "description": "", "efforts": ["low", "high"]}]}

    monkeypatch.setattr(usage, "read", read)
    settings.set_agent("claude-code", profile=account)
    assert _json(capsys, "usage", "claude-code")["profile"] == account
    assert _json(capsys, "usage", "claude-code", "--profile", "")["profile"] == ""
    assert asked == [("claude-code", account), ("claude-code", "")]
    assert "unknown agent" in _json(capsys, "usage", "own-model", code=1)["error"] and len(asked) == 2
    assert cli.main(["usage", "claude-code"]) == 0
    text = capsys.readouterr().out
    assert "Session: 40% left" in text and "Week: Unknown" in text and "0%" not in text.replace("40%", "")


def test_health(monkeypatch, capsys):
    check = {"id": "claude-code", "name": "Claude Code", "state": "failed", "default": True, "profile": "", "version": "",
             "usage": "unknown", "step": "version", "hint": "Update it", "log": ["line"], "exit_code": 1, "time": "t"}

    def checks(on_check=None):
        if on_check:
            on_check(check)
        return [check]

    monkeypatch.setattr(health, "checks", checks)
    settings.set_value("writer", "claude-code")
    result = {"version": __version__, "default": "claude-code", "checks": [check]}
    assert _json(capsys, "health") == result
    assert cli.main(["health", "--progress"]) == 0
    assert [json.loads(x) for x in capsys.readouterr().out.splitlines()] == [{"event": "check", **check}, result]
    assert cli.main(["health"]) == 0
    assert "Claude Code: failed (default) Update it" in capsys.readouterr().out


# ---------- the choice of a run ----------

def test_flags_apply_to_one_run_and_leave_the_defaults(pack, agent, account, capsys):
    settings.set_agent("claude-code", profile=account, model="haiku", effort="medium")
    run = ["generate", str(pack), "--writer", "claude-code"]
    _json(capsys, *run, "--docs", "ops")
    _json(capsys, *run, "--docs", "ops", "--agent-profile", "", "--agent-model", "opus", "--effort", "max")
    _json(capsys, *run, "--docs", "ops", "--agent-model", "")
    assert [choice for choice, _ in agent.sessions] == [
        writers.Choice(account, "haiku", "medium"), writers.Choice("", "opus", "max"), writers.Choice(account, "", "medium")]
    assert settings.agent("claude-code") == {"profile": account, "model": "haiku", "effort": "medium", "light": ""}


def test_the_state_check_uses_the_choice(sample_repo, agent, account, monkeypatch, capsys):
    seen = []
    ready = {"id": "claude-code", "name": "Claude Code", "state": "ready", "hint": ""}
    monkeypatch.setattr(writers, "state", lambda writer, choice=None: seen.append((writer, choice)) or ready)
    flags = ["--writer", "claude-code", "--agent-profile", account, "--effort", "high", "--docs", "ops"]
    s = _json(capsys, "scan", str(sample_repo), "--profile", "quick", *flags)
    _json(capsys, "generate", s["pack"], *flags)
    chosen = writers.Choice(account, "", "high")
    assert seen == [("claude-code", chosen)] * 2 and [c for c, _ in agent.sessions] == [chosen] * 2


@pytest.mark.parametrize("command", ["scan", "generate"])
@pytest.mark.parametrize("flags", [["--agent-profile", ""], ["--agent-model", "opus"], ["--effort", "low"]])
def test_agent_flags_need_an_agent(sample_repo, pack, agent, capsys, command, flags):
    target = [command, str(sample_repo if command == "scan" else pack)]
    before = (pack / "manifest.json").read_bytes()
    for writer in (["--writer", "own-model"], []):
        assert "--writer claude-code" in _json(capsys, *target, *writer, *flags, code=1)["error"]
    assert (pack / "manifest.json").read_bytes() == before and agent.prompts == []


def test_a_wrong_choice_is_refused_before_the_scan(sample_repo, agent, isolated_home, capsys):
    for flags in (["--effort", "ultra"], ["--agent-model", "a b"], ["--agent-profile", "missing"]):
        assert _json(capsys, "scan", str(sample_repo), "--writer", "claude-code", *flags, code=1)["error"]
    assert not (isolated_home / "packs").exists()


def test_a_rejected_model_keeps_the_scan(sample_repo, agent, capsys):
    def reject(doc_id, prompt):
        raise writers.WriterStopped("Claude Code cannot use this model. Choose another model.")

    agent.reply = reject
    s = _json(capsys, "scan", str(sample_repo), "--profile", "quick", "--writer", "claude-code", "--agent-model", "nope")
    assert s["files"] and {d["error"] for d in s["documents"]} == {"Claude Code cannot use this model. Choose another model."}
    agent.reply = lambda *a: GOOD
    assert all(r["ok"] for r in _json(capsys, "generate", s["pack"], "--writer", "claude-code"))
