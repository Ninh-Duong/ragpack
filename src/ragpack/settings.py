"""App settings (settings.json) and the Claude API key in the OS credential store."""

import json
import re
from pathlib import Path

from ragpack.paths import data_dir

SERVICE, USER = "ragpack", "anthropic"
WRITERS = ("claude-code", "own-model", "none")  # who writes the documents; "" means not chosen yet
DEFAULTS = {"provider": "none", "model": "", "ollama_url": "http://localhost:11434", "api_key_set": False, "writer": "",
            "agents": {}}
CHOICES = {"provider": {"none", "claude", "ollama"}, "writer": {"", *WRITERS}}

AGENTS = ("claude-code",)  # writers with a profile, a model and an effort of their own
EFFORTS = ("low", "medium", "high", "xhigh", "max")  # without the modes that start subagents
AGENT_DEFAULTS = {"profile": "", "model": "", "effort": "low"}  # "": the default account, the agent's own model
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@\[\]-]{0,199}")  # never starts like a command-line option


def _file() -> Path:
    return data_dir() / "settings.json"


def load() -> dict:
    saved = json.loads(_file().read_text(encoding="utf-8")) if _file().is_file() else {}
    known = {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}  # drops retired keys (theme)
    agents = known["agents"] if isinstance(known["agents"], dict) else {}
    return {**known, "agents": {k: _agent_values(v) for k, v in agents.items() if k in AGENTS}}


def _save(s: dict) -> dict:
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(s, indent=1), encoding="utf-8")
    return s


def set_value(key: str, value: str) -> dict:
    if key not in DEFAULTS or key in ("api_key_set", "agents"):
        raise ValueError(f"unknown setting {key!r}")
    if key in CHOICES and value not in CHOICES[key]:
        raise ValueError(f"{key} must be one of {', '.join(sorted(CHOICES[key] - {''}))}")
    return _save({**load(), key: value})


def _valid(key: str, value: object) -> bool:
    if not isinstance(value, str):
        return False
    if key == "effort":
        return value in EFFORTS
    return key == "profile" or not value or bool(MODEL.fullmatch(value))


def _agent_values(saved: object) -> dict:
    """The saved values of one agent; a missing or damaged value becomes its default."""
    saved = saved if isinstance(saved, dict) else {}
    return {k: saved[k] if _valid(k, saved.get(k)) else default for k, default in AGENT_DEFAULTS.items()}


def _profile(value: str) -> str:
    """An existing folder as an absolute path. Never repeats the path, which holds the user's name."""
    if not value:
        return ""
    try:
        folder = Path(value).expanduser()
        if folder.is_absolute() and folder.is_dir():
            return str(folder.resolve())
    except (OSError, ValueError, RuntimeError):  # not a path at all
        pass
    raise ValueError("the profile must be the full path of an existing folder")


def with_changes(agent_id: str, profile: str | None = None, model: str | None = None, effort: str | None = None) -> dict:
    """The saved values of an agent with these changes, checked but not saved; None keeps a value."""
    current = agent(agent_id)
    changes = {k: v for k, v in (("profile", profile), ("model", model), ("effort", effort)) if v is not None}
    if not _valid("model", changes.get("model", "")):
        raise ValueError("the model name may only hold letters, digits and . _ : / @ [ ] - and starts with a letter or digit")
    if not _valid("effort", changes.get("effort", "low")):
        raise ValueError(f"effort must be one of {', '.join(EFFORTS)}")
    if "profile" in changes:
        changes["profile"] = _profile(changes["profile"])
    return {**current, **changes}


def agent(agent_id: str) -> dict:
    """The saved profile, model and effort of an agent, filled with the defaults."""
    if agent_id not in AGENTS:
        raise ValueError(f"unknown agent {agent_id!r}; use one of {', '.join(AGENTS)}")
    return _agent_values(load()["agents"].get(agent_id))


def set_agent(agent_id: str, profile: str | None = None, model: str | None = None, effort: str | None = None) -> dict:
    values = with_changes(agent_id, profile, model, effort)
    s = load()
    _save({**s, "agents": {**s["agents"], agent_id: values}})
    return values


def set_key(key: str) -> dict:
    import keyring
    key = key.strip()
    if not key:
        raise ValueError("empty API key")
    keyring.set_password(SERVICE, USER, key)
    _save({**load(), "api_key_set": True})
    return {"api_key_set": True, "last4": key[-4:]}


def remove_key() -> dict:
    import keyring
    try:
        keyring.delete_password(SERVICE, USER)
    except keyring.errors.PasswordDeleteError:
        pass
    _save({**load(), "api_key_set": False})
    return {"api_key_set": False}


def api_key() -> str | None:
    if not load()["api_key_set"]:
        return None
    import keyring
    return keyring.get_password(SERVICE, USER)
