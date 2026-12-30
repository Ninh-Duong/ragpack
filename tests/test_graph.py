"""Feature 008: import graph, PageRank repo map, module dependency diagram, impact, MCP surface."""

import asyncio
import json
import subprocess
from pathlib import Path

import pytest
from conftest import FAKE_AWS_KEY, _git
from mcp.server.mcpserver.exceptions import ResourceError

from ragpack import cli, codemap, graph, llm, mcp_server
from ragpack import impact as imp
from ragpack import pack as pk
from ragpack.paths import pack_dir_for


def _entries(langs: dict[str, tuple[str, list[str]]]) -> list[dict]:
    return [{"path": p, "language": lang, "import_names": names} for p, (lang, names) in langs.items()]


# ---------- import names and resolution ----------

def test_python_import_names():
    st = ["import os", "from a.b import (c,\n  d)  # note", "from . import util", "from ..x import y as z",
          "import p.q as r, s", "from m import *"]
    assert graph.import_names(st, "python") == ["os", "a.b", "a.b.c", "a.b.d", ".", ".util", "..x", "..x.y",
                                                "p.q", "s", "m"]


def test_quoted_import_names_for_js_and_go():
    assert graph.import_names(["import x from './a'", 'import "../b.js";'], "typescript") == ["./a", "../b.js"]
    assert graph.import_names(['import (\n  "fmt"\n  "example.com/m/internal/util"\n)'], "go") == [
        "fmt", "example.com/m/internal/util"]


def test_resolve_python_relative_absolute_and_src_layout():
    entries = _entries({
        "src/pkg/__init__.py": ("python", []),
        "src/pkg/a.py": ("python", [".", ".b", "os"]),
        "src/pkg/b.py": ("python", ["pkg.a", "pkg"]),
        "src/pkg/sub/c.py": ("python", ["..a", "..sub.c"]),
        "tests/test_a.py": ("python", ["pkg.a", "pkg.a.thing", "helpers"]),
        "tests/helpers.py": ("python", []),
    })
    graph.resolve(entries)
    got = {e["path"]: e["imports"] for e in entries}
    assert got["src/pkg/a.py"] == ["src/pkg/__init__.py", "src/pkg/b.py"]
    assert got["src/pkg/b.py"] == ["src/pkg/__init__.py", "src/pkg/a.py"]
    assert got["src/pkg/sub/c.py"] == ["src/pkg/a.py"]  # its own path is never an import
    assert got["tests/test_a.py"] == ["src/pkg/a.py", "tests/helpers.py"]


def test_resolve_js_relative_and_go_folders():
    entries = _entries({
        "web/app.ts": ("typescript", ["./util", "../lib/x.js", "./comp", "react"]),
        "web/util.ts": ("typescript", []),
        "web/comp/index.tsx": ("tsx", []),
        "lib/x.ts": ("typescript", []),
        "cmd/main.go": ("go", ["fmt", "example.com/m/internal/util"]),
        "internal/util/a.go": ("go", []),
        "internal/util/b.go": ("go", []),
        "internal/util/a_test.go": ("go", []),
        "README.md": (None, ["./web/app.ts"]),
    })
    graph.resolve(entries)
    got = {e["path"]: e["imports"] for e in entries}
    assert got["web/app.ts"] == ["lib/x.ts", "web/comp/index.tsx", "web/util.ts"]
    assert got["cmd/main.go"] == ["internal/util/a.go", "internal/util/b.go"]
    assert got["README.md"] == [] and got["web/util.ts"] == []


# ---------- PageRank ----------

def test_pagerank_is_deterministic_and_ranks_the_most_imported_first():
    g = {"a": ["core"], "b": ["core", "util"], "c": ["core"], "core": ["util"], "util": [], "lonely": []}
    rank = graph.pagerank(g)
    assert abs(sum(rank.values()) - 1) < 1e-9
    assert rank["core"] > rank["a"] and rank["util"] > rank["a"] and rank == graph.pagerank(dict(reversed(g.items())))
    cmap = {"files": [{"path": p, "imports": t} for p, t in g.items()]}
    order = graph.ranked(cmap)
    assert order[:2] == ["util", "core"] and order[2:] == ["a", "b", "c", "lonely"]  # ties in path order


def test_pagerank_empty_and_graphless_packs_keep_path_order():
    assert graph.pagerank({}) == {}
    cmap = {"files": [{"path": p} for p in ("b.py", "a.py", "c.py")]}  # format 1.2 entries: no imports
    assert graph.ranked(cmap) == ["a.py", "b.py", "c.py"]


def test_own_model_context_follows_the_repo_map():
    f = lambda p, imports=(), role="source": {"path": p, "role": role, "entry_point": False,  # noqa: E731
                                               "imports": list(imports)}
    cmap = {"files": [f("README.md", role="docs"), f("a.py", ["z.py"]), f("b.py", ["z.py"]), f("z.py")]}
    assert llm._relevant_files("architecture", cmap) == ["z.py", "a.py", "b.py"]
    old = {"files": [{k: v for k, v in e.items() if k != "imports"} for e in cmap["files"]]}
    assert llm._relevant_files("architecture", old) == ["a.py", "b.py", "z.py"]


# ---------- code map, tree and rescans ----------

def test_assemble_adds_module_dependencies_and_tree_diagram():
    entries = [{"path": p, "language": "python", "lines": 1, "role": "source", "entry_point": False,
                "symbols": [], "import_names": n}
               for p, n in (("src/app/main.py", ["app.util"]), ("src/app/util.py", []),
                            ("tests/test_main.py", ["app.main"]))]
    cmap = codemap.assemble(entries)
    deps = {m["name"]: m["depends_on"] for m in cmap["modules"]}
    assert deps == {"src/app": [], "tests": ["src/app"]}
    tree = codemap.render_tree(cmap)
    assert "## Module dependencies" in tree and '("tests") --> ' in tree
    assert "- `src/app/main.py`: imported by 1 files [src/app/main.py]" in tree
    assert tree == codemap.render_tree(codemap.assemble(entries))
    alone = codemap.render_tree(codemap.assemble(entries[1:2]))
    assert "No imports between modules were resolved." in alone and "Most imported" not in alone


def test_scan_stores_imports_and_rescans_keep_them(sample_repo, python_parser):
    (sample_repo / "src/app/main.py").write_text("import sys\nfrom app import extra\n", encoding="utf-8")
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    files = {f["path"]: f for f in pk.load_json(pack, "codemap.json")["files"]}
    assert files["tests/test_main.py"]["imports"] == ["src/app/main.py"]
    assert files["src/app/main.py"]["imports"] == ["src/app/__init__.py"]  # app.extra does not exist yet
    (sample_repo / "src/app/extra.py").write_text("X = 1\n", encoding="utf-8")
    pk.scan(sample_repo, "quick")
    manifest = pk.load_manifest(pack)
    assert manifest["pack_format_version"] == pk.PACK_FORMAT_VERSION and manifest["incremental"]["files_parsed"] == 1
    files = {f["path"]: f for f in pk.load_json(pack, "codemap.json")["files"]}
    assert files["src/app/main.py"]["imports"] == ["src/app/__init__.py", "src/app/extra.py"]  # reused, re-resolved
    assert files["tests/test_main.py"]["import_names"] == ["app.main", "app.main.Converter"]
    tree = pk.read_document(pk.doc_path(pack, "tree"))[1]
    assert "## Module dependencies" in tree and '("tests") --> ' in tree


def test_format_1_2_pack_rescans_in_full_and_gains_imports(sample_repo, python_parser):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    manifest = pk.load_manifest(pack)
    manifest["pack_format_version"] = "1.2"
    pk.save_manifest(pack, manifest)
    cmap = pk.load_json(pack, "codemap.json")
    for f in cmap["files"]:
        f.pop("imports"), f.pop("import_names")
    (pack / "codemap.json").write_text(json.dumps(cmap), encoding="utf-8")
    assert graph.ranked(cmap) == sorted(f["path"] for f in cmap["files"])
    pk.scan(sample_repo, "quick")
    assert pk.load_manifest(pack)["incremental"]["files_reused"] == 0
    assert all("imports" in f for f in pk.load_json(pack, "codemap.json")["files"])


# ---------- impact ----------

def _impact_repo(sample_repo: Path) -> Path:
    pk.scan(sample_repo, "quick")
    (sample_repo / "src/app/main.py").write_text("def main():\n    pass\n", encoding="utf-8")
    (sample_repo / "notes.txt").write_text("untracked\n", encoding="utf-8")
    return pack_dir_for(sample_repo)


def test_impact_lists_changed_modules_documents_and_importers(sample_repo, python_parser):
    pack = _impact_repo(sample_repo)
    r = imp.impact(pack)
    assert r["base"] == "HEAD" and r["changed"] == ["notes.txt", "src/app/main.py"]
    assert r["modules"] == ["(root)", "src/app"]
    assert r["importers"] == ["tests/test_main.py"]
    assert set(r["documents"]) == {"tree", "modules/src-app"}
    assert not any("pass" in json.dumps(v) for v in r.values())  # paths only, no content


def test_impact_against_a_base_revision(sample_repo, python_parser):
    pack = _impact_repo(sample_repo)
    (sample_repo / "notes.txt").unlink()
    _git(sample_repo, "add", "-A")
    _git(sample_repo, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "two")
    assert imp.impact(pack)["changed"] == []
    r = imp.impact(pack, "HEAD~1")
    assert r["changed"] == ["src/app/main.py"] and r["importers"] == ["tests/test_main.py"]


@pytest.mark.parametrize("base", ["--output=x", "HEAD;rm", "a b", "no-such-rev"])
def test_impact_rejects_bad_revisions(sample_repo, base):
    pack = _impact_repo(sample_repo)
    with pytest.raises(ValueError):
        imp.impact(pack, base)


def test_impact_cli_and_mcp(sample_repo, python_parser, capsys):
    pack = _impact_repo(sample_repo)
    assert cli.main(["impact", str(pack), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["importers"] == ["tests/test_main.py"]
    assert cli.main(["impact", str(pack), "--base=-x"]) == 1
    assert json.loads(mcp_server.impact(str(pack)))["changed"] == ["notes.txt", "src/app/main.py"]


def test_impact_reports_a_missing_git(sample_repo, monkeypatch):
    pack = _impact_repo(sample_repo)
    monkeypatch.setattr(imp.programs.subprocess, "run", lambda *a, **k: subprocess.CompletedProcess(a, 128, b"", b"fatal: x"))
    with pytest.raises(ValueError, match="git diff failed: fatal: x"):
        imp.impact(pack)


# ---------- MCP surface ----------

def test_get_doc_replaces_get_tree(sample_repo):
    pack = pk.scan(sample_repo, "quick")["pack"]
    tree = mcp_server.get_doc(pack, "tree")
    assert tree.startswith("# Folder tree") and mcp_server.get_tree(pack) == tree
    assert mcp_server.get_doc(pack, "security").startswith("# Security posture")
    for bad in ("../manifest", "nope"):
        with pytest.raises(ValueError, match="unknown document"):
            mcp_server.get_doc(pack, bad)
    with pytest.raises(ValueError, match="pending"):
        mcp_server.get_doc(pack, "overview")
    tools = {t.name: t for t in asyncio.run(mcp_server.server.list_tools())}
    assert "Deprecated" in tools["get_tree"].description and "impact" in tools


def _read(uri: str) -> str:
    return "".join(c.content for c in asyncio.run(mcp_server.server.read_resource(uri)))


def test_resources_serve_redacted_documents_and_llms(sample_repo):
    pack = Path(pk.scan(sample_repo, "quick")["pack"])
    name = pack.name
    assert pk.write_doc(pack, "modules/src-app", "App", "The app converts text [src/app/main.py:1-2].")["ok"]
    doc = pk.doc_path(pack, "modules/src-app")
    doc.write_text(doc.read_text(encoding="utf-8") + f"aws_key = '{FAKE_AWS_KEY}'\n", encoding="utf-8")
    body = _read(f"ragpack://packs/{name}/docs/modules/src-app")
    assert "converts text" in body and FAKE_AWS_KEY not in body
    assert _read(f"ragpack://packs/{name}/docs/tree").startswith("# Folder tree")
    assert _read(f"ragpack://packs/{name}/llms.txt") == (pack / "llms.txt").read_text(encoding="utf-8")
    listed = json.loads(_read("ragpack://packs"))
    assert [p["name"] for p in listed] == [name]
    for bad in (f"ragpack://packs/{name}/docs/..%2Fmanifest", "ragpack://packs/.x/llms.txt",
                f"ragpack://packs/{name}/docs/nope"):
        with pytest.raises((ResourceError, ValueError)):
            _read(bad)


def test_write_pending_docs_prompt():
    prompts = {p.name for p in asyncio.run(mcp_server.server.list_prompts())}
    assert prompts == {"write-pending-docs"}
    result = asyncio.run(mcp_server.server.get_prompt("write-pending-docs", {"repo": "demo", "profile": "quick"}))
    text = result.messages[0].content.text
    order = [text.index(s) for s in ('scan(repo="demo", profile="quick")', "write_doc(", "build_index(")]
    assert order == sorted(order) and "citation_errors" in text
