"""App settings (settings.json) and the Claude API key in the OS credential store."""

import json
from pathlib import Path

from ragpack.paths import data_dir

SERVICE, USER = "ragpack", "anthropic"
WRITERS = ("claude-code", "own-model", "none")  # who writes the documents; "" means not chosen yet
DEFAULTS = {"provider": "none", "model": "", "ollama_url": "http://localhost:11434", "api_key_set": False, "writer": ""}
CHOICES = {"provider": {"none", "claude", "ollama"}, "writer": {"", *WRITERS}}


def _file() -> Path:
    return data_dir() / "settings.json"


def load() -> dict:
    saved = json.loads(_file().read_text(encoding="utf-8")) if _file().is_file() else {}
    return {**DEFAULTS, **{k: v for k, v in saved.items() if k in DEFAULTS}}  # drops retired keys (theme)


def _save(s: dict) -> dict:
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(s, indent=1), encoding="utf-8")
    return s


def set_value(key: str, value: str) -> dict:
    if key not in DEFAULTS or key == "api_key_set":
        raise ValueError(f"unknown setting {key!r}")
    if key in CHOICES and value not in CHOICES[key]:
        raise ValueError(f"{key} must be one of {', '.join(sorted(CHOICES[key] - {''}))}")
    return _save({**load(), key: value})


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
