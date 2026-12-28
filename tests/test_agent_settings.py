"""Saved defaults per agent and the profiles found on this computer."""

import json
import sys
from pathlib import Path

import pytest

from ragpack import settings, writers

DEFAULT = {"profile": "", "model": "", "effort": "low"}


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "home"
    folder.mkdir()
    monkeypatch.setattr(Path, "home", lambda: folder)
    for name in ("CLAUDE_CONFIG_DIR", *writers.ACCOUNT_VARS):
        monkeypatch.delenv(name, raising=False)
    return folder


def _save(text: str) -> None:
    settings._file().parent.mkdir(parents=True, exist_ok=True)
    settings._file().write_text(text, encoding="utf-8")


def _account(folder: Path, name: str = ".credentials.json") -> str:
    folder.mkdir()
    (folder / name).write_text("never read")
    return str(folder.resolve())


def test_old_settings_file_gives_the_former_behaviour():
    _save(json.dumps({"provider": "ollama", "writer": "claude-code", "theme": "dark"}))
    assert settings.agent("claude-code") == DEFAULT and writers.choice("claude-code") == writers.Choice()
    assert settings.load()["provider"] == "ollama" and settings.load()["writer"] == "claude-code"


def test_values_are_saved_one_by_one(tmp_path):
    settings.set_agent("claude-code", model="opus[1m]")
    settings.set_agent("claude-code", profile=str(tmp_path), effort="max")
    settings.set_value("writer", "claude-code")
    saved = {"profile": str(tmp_path.resolve()), "model": "opus[1m]", "effort": "max"}
    assert settings.agent("claude-code") == saved
    assert settings.set_agent("claude-code", profile="", model="") == {**DEFAULT, "effort": "max"}


@pytest.mark.parametrize("agents, expected", [
    ("x", DEFAULT), (None, DEFAULT), ({"claude-code": 3}, DEFAULT),
    ({"claude-code": {"model": "--mcp-config", "effort": ["low"], "profile": 1}}, DEFAULT),
    ({"claude-code": {"model": "opus", "effort": "ultracode", "extra": 1}, "other": {}}, {**DEFAULT, "model": "opus"}),
])
def test_damaged_values_become_defaults(agents, expected):
    _save(json.dumps({"agents": agents}))
    assert settings.agent("claude-code") == expected and set(settings.load()["agents"]) <= {"claude-code"}


@pytest.mark.parametrize("change", [
    {"model": "--dangerously-skip-permissions"}, {"model": "a b"}, {"model": "a&b"}, {"model": "x" * 201}, {"model": "opus\n"},
    {"effort": "ultracode"}, {"effort": ""}, {"profile": "relative"}, {"profile": "\0"},
])
def test_invalid_values_are_refused(change):
    with pytest.raises(ValueError):
        settings.set_agent("claude-code", **change)
    with pytest.raises(ValueError):
        writers.choice("claude-code", **change)
    assert settings.agent("claude-code") == DEFAULT


def test_unknown_agent_and_generic_setter():
    for call in (settings.agent, settings.set_agent, writers.profiles, writers.choice):
        with pytest.raises(ValueError, match="unknown agent"):
            call("other")
    with pytest.raises(ValueError, match="unknown setting"):
        settings.set_value("agents", "x")


def test_missing_folder_is_refused_without_its_path(tmp_path):
    with pytest.raises(ValueError) as e:
        settings.set_agent("claude-code", profile=str(tmp_path / "gone"))
    assert str(tmp_path) not in str(e.value)


def test_choice_overrides_do_not_change_the_defaults(tmp_path):
    settings.set_agent("claude-code", model="opus")
    assert writers.choice("claude-code", effort="high") == writers.Choice("", "opus", "high")
    assert writers.choice("claude-code", model="") == writers.Choice()
    assert settings.agent("claude-code") == {**DEFAULT, "model": "opus"}


def test_vanished_saved_profile_still_loads_and_is_not_replaced(tmp_path, monkeypatch):
    folder = tmp_path / ".claude-old"
    folder.mkdir()
    settings.set_agent("claude-code", profile=str(folder))
    folder.rmdir()
    monkeypatch.setattr(writers, "_command", lambda: [sys.executable])
    assert writers.choice("claude-code", effort="high").profile == str(folder.resolve())
    s = writers.state("claude-code")
    assert s["state"] == "not-configured" and ".claude-old" in s["hint"] and str(tmp_path) not in s["hint"]
    assert settings.set_agent("claude-code", model="opus")["profile"] == str(folder.resolve())


def test_profiles_are_found(home, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    main, work = _account(home / ".claude"), _account(home / ".claude-work")
    signed_out = _account(home / ".claude-new", ".claude.json")
    (home / ".claude-empty").mkdir()
    (home / ".claude-backup.zip").write_text("")
    elsewhere = _account(tmp_path / "elsewhere")
    settings.set_agent("claude-code", profile=elsewhere)
    assert writers.profiles("claude-code") == [
        {"path": "", "name": "Default account", "signed_in": True},
        {"path": main, "name": ".claude", "signed_in": True},
        {"path": signed_out, "name": ".claude-new", "signed_in": False},
        {"path": work, "name": ".claude-work", "signed_in": True},
        {"path": elsewhere, "name": "elsewhere", "signed_in": True}]
    settings.set_agent("claude-code", profile=work)
    assert len(writers.profiles("claude-code")) == 4  # the saved one is not listed twice


def test_missing_saved_profile_stays_visible(home, tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    folder = tmp_path / "gone"
    folder.mkdir()
    settings.set_agent("claude-code", profile=str(folder))
    folder.rmdir()
    assert writers.profiles("claude-code") == [
        {"path": "", "name": "Default account", "signed_in": False},
        {"path": str(folder.resolve()), "name": "gone", "signed_in": False}]


def test_sign_in_state_that_cannot_be_known(home, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "x")  # may sign in the default account, never a chosen folder
    _account(home / ".claude", ".claude.json")
    assert [p["signed_in"] for p in writers.profiles("claude-code")] == [None, False]
    monkeypatch.setattr(sys, "platform", "darwin")
    assert [p["signed_in"] for p in writers.profiles("claude-code")] == [None, None]
