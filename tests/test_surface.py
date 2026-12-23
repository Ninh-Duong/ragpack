import asyncio
import json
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



def test_mcp_output_is_compact_and_redacted():
    from ragpack import mcp_server
    secret = "AKIA" + "Q7RX2M4P9TZW6K3B"
    out = mcp_server._out({"a": [1, 2], "b": {"key": f"aws = '{secret}'"}})
    assert "\n" not in out and ": " not in out and ", " not in out and secret not in out
    assert json.loads(out)["a"] == [1, 2]


def test_get_codemap_pages(sample_repo):
    from ragpack import mcp_server
    pack = pk.scan(sample_repo, "quick")["pack"]
    files = json.loads(mcp_server.get_codemap(pack, "src/app", 0, 1000))
    assert files["total"] == len(files["items"]) >= 3 and files["next_offset"] is None
    seen, offset = [], 0
    while offset is not None:
        page = json.loads(mcp_server.get_codemap(pack, "src/app", offset, 1))
        assert len(page["items"]) <= 1 and page["total"] == files["total"]
        seen += [f["path"] for f in page["items"]]
        offset = page["next_offset"]
    assert seen == [f["path"] for f in files["items"]]
    modules = json.loads(mcp_server.get_codemap(pack))
    assert modules["offset"] == 0 and {m["name"] for m in modules["items"]} >= {"src/app"}
    past = json.loads(mcp_server.get_codemap(pack, None, 999, 5000))
    assert past["items"] == [] and past["next_offset"] is None
