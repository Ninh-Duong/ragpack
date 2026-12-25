import json
import shutil
import sys
import tomllib
import types
from pathlib import Path

import pytest

from ragpack import cli, clients, jsonio, registry, settings
from ragpack import pack as pk


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setattr(clients.Path, "home", classmethod(lambda cls: h))
    monkeypatch.setenv("APPDATA", str(h / "AppData" / "Roaming"))
    return h


def test_registry_status_and_remove(sample_repo):
    pk.scan(sample_repo, "quick")
    [entry] = registry.list_repos()
    assert entry["status"] == "up-to-date" and entry["profile"] == "quick"
    (sample_repo / "README.md").write_text("changed\n", encoding="utf-8")
    assert registry.list_repos()[0]["status"] == "changed"
    pack = entry["pack"]
    assert registry.remove(str(sample_repo)) == {"removed": True, "pack_deleted": False}
    assert registry.list_repos() == []
    assert Path(pack).is_dir()  # pack kept unless delete_pack


def test_repos_remove_says_what_happened_to_the_data(sample_repo, capsys):
    pack = Path(pk.scan(sample_repo, "quick")["pack"])
    remove = ["repos", "--remove", str(sample_repo)]
    assert cli.main(remove) == 0
    assert f"Its data is kept: {pack}" in capsys.readouterr().out and pack.is_dir()
    pk.scan(sample_repo, "quick")
    assert cli.main([*remove, "--delete-pack"]) == 0
    assert f"Its data is deleted: {pack}" in capsys.readouterr().out and not pack.exists()
    pk.scan(sample_repo, "quick")
    shutil.rmtree(pack)
    assert cli.main([*remove, "--delete-pack"]) == 0
    assert "There was no data left" in capsys.readouterr().out


def test_repos_remove_names_the_folder_of_an_outside_pack(sample_repo, tmp_path, capsys):
    pk.scan(sample_repo, "quick", tmp_path / "mine")
    assert cli.main(["repos", "--remove", str(sample_repo)]) == 0
    text = capsys.readouterr().out
    assert f"stays in the folder {tmp_path / 'mine'}" in text and "no longer lists it" in text


def test_registry_missing(sample_repo):
    pk.scan(sample_repo, "quick")
    entries = registry.load()
    entries[0]["path"] = str(sample_repo.parent / "gone")
    jsonio.write_json(registry._file(), entries, indent=1)
    assert registry.list_repos()[0]["status"] == "missing"


def test_connect_json_keeps_other_servers(home):
    cfg = home / ".claude.json"
    cfg.write_text(json.dumps({"mcpServers": {"other": {"command": "x"}}, "theme": "dark"}))
    r = clients.set_connection("claude-code", True)
    data = json.loads(cfg.read_text())
    assert data["mcpServers"]["other"] == {"command": "x"} and data["theme"] == "dark"
    assert data["mcpServers"]["ragpack"]["args"][-1] == "mcp" and r["backup"]
    assert clients.status("claude-code")["status"] == "connected"
    clients.set_connection("claude-code", False)
    assert json.loads(cfg.read_text())["mcpServers"] == {"other": {"command": "x"}}


def test_connect_toml_and_not_found(home):
    assert clients.status("codex")["status"] == "not-found"
    with pytest.raises(ValueError):
        clients.set_connection("codex", True)
    cfg = home / ".codex" / "config.toml"
    cfg.parent.mkdir()
    cfg.write_text('model = "x"\n\n[mcp_servers.other]\ncommand = "y"\n')
    clients.set_connection("codex", True)
    clients.set_connection("codex", True)  # idempotent
    data = tomllib.loads(cfg.read_text())
    assert data["model"] == "x" and data["mcp_servers"]["other"]["command"] == "y"
    assert data["mcp_servers"]["ragpack"]["args"][-1] == "mcp"
    clients.set_connection("codex", False)
    assert "ragpack" not in tomllib.loads(cfg.read_text())["mcp_servers"]


def test_invalid_config_unchanged(home):
    cfg = home / "AppData" / "Roaming" / "Claude" / "claude_desktop_config.json"
    cfg.parent.mkdir(parents=True)
    cfg.write_text("{not json")
    with pytest.raises(ValueError, match="nothing was changed"):
        clients.set_connection("claude-desktop", True)
    assert cfg.read_text() == "{not json"


def test_settings_key_only_in_keyring(monkeypatch):
    store = {}
    fake = types.SimpleNamespace(
        set_password=lambda s, u, k: store.__setitem__((s, u), k),
        get_password=lambda s, u: store.get((s, u)),
        delete_password=lambda s, u: store.pop((s, u)),
        errors=types.SimpleNamespace(PasswordDeleteError=KeyError))
    monkeypatch.setitem(sys.modules, "keyring", fake)
    key = "test-key-" + "x" * 20 + "abcd"
    assert settings.set_key(key) == {"api_key_set": True, "last4": "abcd"}
    assert key not in settings._file().read_text() and settings.api_key() == key
    settings.remove_key()
    assert settings.api_key() is None
    with pytest.raises(ValueError):
        settings.set_value("provider", "gpt")
    assert settings.set_value("provider", "ollama")["provider"] == "ollama"
    with pytest.raises(ValueError):
        settings.set_value("theme", "dark")  # theme lives in the app's localStorage
    assert "theme" not in settings.load()
