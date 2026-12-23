import re
import subprocess
from pathlib import Path

import pytest
from conftest import FAKE_AWS_KEY

from ragpack import agentfiles, cli, index, writeback
from ragpack import pack as pk
from ragpack.paths import pack_dir_for

PREFIX = "ragpack/.ai-context"


def _pack(repo, steer: str = ""):
    if steer:
        (repo / "ragpack.toml").write_text(steer, encoding="utf-8")
    pk.scan(repo, "quick")
    pack = pack_dir_for(repo)
    pk.write_doc(pack, "overview", "Overview", "## Purpose\n\nThe project converts images to text [README.md:3-3].")
    pk.write_doc(pack, pk.module_doc_id("src/app"), "App", f"The app module converts paths [src/app/main.py:4-6].\n\n"
                 f"Key {FAKE_AWS_KEY} [README.md:1-1].")
    index.build(pack)
    return pack


def _patch(r) -> str:
    return Path(r["patch_path"]).read_text(encoding="utf-8")


def test_agents_md(sample_repo):
    pack = _pack(sample_repo, 'focus = "Image conversion"\ninstructions = "Cite the Makefile."\n')
    text = agentfiles.agents_md(pack)
    assert len(text.splitlines()) < 200
    assert text.startswith("# demo: agent guide\n\nThe project converts images to text")
    assert "- Focus: Image conversion" in text and "- Instructions: Cite the Makefile." in text
    assert re.search(r"- \[Overview\]\(docs/overview\.md\): \d+ tokens", text)
    assert "- `src/app` (3 files): [rules](rules/src-app.md), [document](docs/modules/src-app.md)" in text
    assert "## Security" in text and "high " in text


def test_agents_md_cuts_long_module_list(sample_repo, monkeypatch):
    pack = _pack(sample_repo)
    many = [{"name": f"mod{i}", "files": 1} for i in range(400)]
    monkeypatch.setattr(agentfiles, "_modules", lambda p: many)
    text = agentfiles.agents_md(pack)
    assert len(text.splitlines()) < 200
    assert re.search(r"- and \d+ more modules: see `codemap.json`.", text)


def test_skill_and_rules(sample_repo):
    pack = _pack(sample_repo)
    files = agentfiles.generate(pack)
    assert files["CLAUDE.md"] == "@AGENTS.md\n"
    skill = files["SKILL.md"]
    front = skill.split("---\n")[1]
    name = re.search(r"^name: (.+)$", front, re.M).group(1)
    assert re.fullmatch(r"[a-z0-9-]{1,64}", name) and name == "demo-knowledge"
    assert len(re.search(r"^description: (.+)$", front, re.M).group(1)) <= 1026  # JSON quotes
    assert "## References" in skill and "(docs/overview.md)" in skill and "(docs/modules/src-app.md)" in skill
    rule = files["rules/src-app.md"]
    assert "globs: src/app/**" in rule and '  - "src/app/**"' in rule and "alwaysApply: false" in rule
    assert "The app module converts paths" in rule and "(../docs/modules/src-app.md)" in rule
    assert "rules/tests.md" in files and "pending." in files["rules/tests.md"]


def test_writeback_adds_agent_files_redacted_and_applies(sample_repo):
    pack = _pack(sample_repo)
    r = writeback.write_back(pack, sample_repo)
    for name in ("AGENTS.md", "CLAUDE.md", "SKILL.md", "rules/src-app.md"):
        assert f"{PREFIX}/{name}" in r["files"]
    assert all(f.startswith(f"{PREFIX}/") for f in r["files"]) and r["root_pointer"] is None
    patch = _patch(r)
    assert FAKE_AWS_KEY not in patch
    assert all(line.startswith(f"diff --git a/{PREFIX}/") for line in patch.splitlines() if line.startswith("diff --git"))
    check = subprocess.run(["git", "-C", str(sample_repo), "apply", "--check", r["patch_path"]], capture_output=True, text=True)
    assert check.returncode == 0, check.stderr


def _added_root_lines(patch: str, name: str) -> list[str]:
    part = patch.split(f"diff --git a/{name} b/{name}\n", 1)[1].split("diff --git", 1)[0]
    return [ln for ln in part.splitlines() if ln.startswith("+") and not ln.startswith("+++")]


def test_root_pointer_into_existing_agents_md(sample_repo):
    pack = _pack(sample_repo)
    (sample_repo / "AGENTS.md").write_text("# Rules\n\nUse tabs.\n", encoding="utf-8")
    (sample_repo / "CLAUDE.md").write_text("# Claude\n", encoding="utf-8")
    r = writeback.write_back(pack, sample_repo, root_pointer=True)
    assert r["root_pointer"] == "AGENTS.md"
    patch = _patch(r)
    assert _added_root_lines(patch, "AGENTS.md") == ["+" + agentfiles.POINTER]
    assert "a/CLAUDE.md" not in patch
    assert subprocess.run(["git", "-C", str(sample_repo), "apply", "--check", r["patch_path"]]).returncode == 0


def test_root_pointer_into_claude_md_or_new_file(sample_repo):
    pack = _pack(sample_repo)
    (sample_repo / "CLAUDE.md").write_text("# Claude\n", encoding="utf-8")
    r = writeback.write_back(pack, sample_repo, root_pointer=True)
    assert r["root_pointer"] == "CLAUDE.md"
    assert _added_root_lines(_patch(r), "CLAUDE.md") == ["+@ragpack/.ai-context/AGENTS.md"]
    (sample_repo / "CLAUDE.md").unlink()
    r = writeback.write_back(pack, sample_repo, root_pointer=True)
    assert r["root_pointer"] == "AGENTS.md" and "new file mode" in _patch(r).split("a/AGENTS.md b/AGENTS.md", 1)[1][:40]


def test_root_pointer_present_or_secret_context(sample_repo):
    pack = _pack(sample_repo)
    (sample_repo / "AGENTS.md").write_text(f"# Rules\n{agentfiles.POINTER}\n", encoding="utf-8")
    r = writeback.write_back(pack, sample_repo, root_pointer=True)
    assert r["root_pointer"] is None and "a/AGENTS.md b/AGENTS.md" not in _patch(r)
    (sample_repo / "AGENTS.md").write_text(f"# Rules\nkey: {FAKE_AWS_KEY}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="add this line by hand"):
        writeback.write_back(pack, sample_repo, root_pointer=True)


def test_cli_root_pointer_flag(sample_repo, capsys):
    pack = _pack(sample_repo)
    assert cli.main(["writeback", str(pack), str(sample_repo), "--json"]) == 0
    assert '"root_pointer": null' in capsys.readouterr().out
    assert cli.main(["writeback", str(pack), str(sample_repo), "--root-pointer"]) == 0
    assert "Root pointer line added to AGENTS.md" in capsys.readouterr().out
