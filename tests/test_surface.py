import asyncio
import json
from pathlib import Path

import pytest

from ragpack import cli, clients, writeback
from ragpack import pack as pk
from ragpack.mcp_server import server


def test_cli_list_removed():
    with pytest.raises(SystemExit) as e:
        cli.main(["list"])
    assert e.value.code == 2


def test_mcp_has_no_profiles_tool_and_scan_names_profiles():
    tools = {t.name: t for t in asyncio.run(server.list_tools())}
    assert "profiles" not in tools
    assert all(name in tools["scan"].description for name in ("quick", "standard", "deep"))


def test_writeback_claude_imports_agents_and_skips_lock_files(sample_repo):
    pack = Path(pk.scan(sample_repo, "quick")["pack"])
    (pack / "manifest.json.lock").write_text("", encoding="utf-8")
    (pack / "findings.json.tmp").write_text("{}", encoding="utf-8")
    files = writeback.pack_files(pack)
    prefix = writeback.PREFIX
    assert files[f"{prefix}/CLAUDE.md"] == "@AGENTS.md\n"
    assert files[f"{prefix}/AGENTS.md"] == writeback.GUIDE
    assert not [f for f in files if f.endswith((".lock", ".tmp"))]


def test_set_connection_round_trip(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(clients.Path, "home", classmethod(lambda cls: home))
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    cfg = home / ".claude.json"
    cfg.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    assert clients.set_connection("claude-code", True)["status"] == "connected"
    assert clients.status("claude-code")["status"] == "connected"
    assert clients.set_connection("claude-code", False)["status"] == "not-connected"
    assert json.loads(cfg.read_text(encoding="utf-8"))["mcpServers"] == {}
