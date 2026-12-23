import asyncio
from pathlib import Path

import pytest

from ragpack import cli, writeback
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
    assert files[f"{prefix}/AGENTS.md"].startswith("# demo: agent guide")
    assert not [f for f in files if f.endswith((".lock", ".tmp"))]

