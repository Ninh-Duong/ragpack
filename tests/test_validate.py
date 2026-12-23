"""Feature 007: Mermaid checks and claim-support warnings in write_doc."""

from pathlib import Path

import pytest

from ragpack import codemap, validate
from ragpack import pack as pk
from ragpack.paths import pack_dir_for

FILES = {"src/app/main.py": 14, "src/app/util.py": 2, "Makefile": 8, "README.md": 5}
ROOT = Path(__file__).resolve().parents[1]


def _mmd(*lines: str) -> str:
    return "Intro.\n\n```mermaid\n" + "\n".join(lines) + "\n```\n"


@pytest.mark.parametrize("lines, needle", [
    (("grpah TD", "A --> B"), "unknown diagram type 'grpah'"),
    ((), "empty diagram"),
    (("%% only a comment",), "empty diagram"),
    (("flowchart LR", "A[start --> B"), "unbalanced brackets"),
    (("graph TD", "A(one] --> B"), "unbalanced brackets"),
    (("graph TD", 'A["label] --> B'), "unbalanced double quotes"),
    (("graph TD", "A{decide --> B"), "unbalanced brackets"),
])
def test_certain_errors(lines, needle):
    errors, _ = validate.mermaid(_mmd(*lines), FILES)
    assert errors and needle in errors[0], errors


@pytest.mark.parametrize("lines", [
    ("graph TD", "A[Start] --> B{Is it?}", "B -->|Yes| C((Done))", "B -- No --> D>Retry]", 'E["text (with] parens"]'),
    ("flowchart LR", "subgraph s[Group]", "  db[(Database)] --> x[[Sub]]", "end", "A@{ shape: rect }"),
    ("---", "title: Demo", "---", "%%{init: {'theme': 'dark'}}%%", "flowchart TD", "A --> B"),
    ("erDiagram", "CUSTOMER ||--o{ ORDER : places", "ORDER {", "  string id", "}"),
    ("classDiagram", "class Animal {", "  +String name", "  +eat() void", "}", "Animal <|-- Duck"),
    ("stateDiagram-v2", "[*] --> Still", "state Moving {", "  [*] --> Fast", "}"),
    ("sequenceDiagram", "A->>B: hello", "Note over A,B: text"),
])
def test_valid_diagrams_have_no_errors(lines):
    errors, warnings = validate.mermaid(_mmd(*lines), FILES)
    assert errors == [] and warnings == []


def test_other_types_report_imbalance_as_warning():
    errors, warnings = validate.mermaid(_mmd("sequenceDiagram", "A->>B: call (unclosed", 'B->>A: "odd'), FILES)
    assert errors == [] and len(warnings) == 2


def test_node_paths_checked():
    body = _mmd("graph TD", "a[src/app/main.py] --> b[src/missing.py]", "c[src/app/] --> d[docs/]",
                "e[first<br/>second] --> f[https://example.invalid/x/y.html]", "g[HTTP/1.1 and/or I/O] --> h[/route/]",
                'i["./src/app/util.py"]')
    errors, warnings = validate.mermaid(body, FILES)
    assert errors == []
    assert [w.split("node path ")[1].split()[0] for w in warnings] == ["src/missing.py", "docs/"]


def test_several_blocks_are_numbered():
    body = _mmd("graph TD", "A --> B") + _mmd("pie", '"a" : 1') + _mmd("nope")
    errors, _ = validate.mermaid(body, FILES)
    assert errors == ["mermaid block 3: unknown diagram type 'nope'; start with graph, flowchart, sequenceDiagram, "
                      "classDiagram, stateDiagram, erDiagram or another Mermaid type"]


def test_ragpack_tree_and_docs_diagrams_pass(sample_repo):
    pk.scan(sample_repo, "quick")
    cmap = pk.load_json(pack_dir_for(sample_repo), "codemap.json")
    tree = codemap.render_tree(cmap)
    assert validate.blocks(tree) and validate.mermaid(tree, {f["path"]: 1 for f in cmap["files"]})[0] == []
    for doc in sorted((ROOT / "docs").glob("*.md")):
        text = doc.read_text(encoding="utf-8")
        assert validate.mermaid(text, {})[0] == [], doc.name


# ---------- claim support ----------

CITED = {"Makefile": ["install:", "\tpip install -r requirements.txt", "", "run:", "\tpython -m app.main"],
         "src/app/main.py": ["import sys", "", "", "class Converter:", "    def convert(self, path):",
                             "        return path.upper()"]}


def test_unrelated_citation_warns():
    warnings = validate.support("Database migrations run nightly on the cluster [Makefile:1-2].", CITED)
    assert warnings == ['"Database migrations run nightly on the cluster." shares no terms with [Makefile:1-2]']


def test_honest_sentences_do_not_warn():
    body = ("## Usage\n\nInstall the requirements with pip [Makefile:1-2]. The Converter class upper-cases "
            "paths [src/app/main.py:4-6].\n\n- Run the application module with python [Makefile:4-5].\n"
            "| Command | Purpose |\n|---|---|\n| install | installs requirements [Makefile:1-2] |\n"
            "The configured converters live in main [src/app/main.py:5-6].")
    assert validate.support(body, CITED) == []


def test_support_skips_whole_file_short_and_code():
    body = ("Totally unrelated words about kittens [Makefile].\n\nShort [Makefile:1-2].\n\n"
            "```\nkittens and puppies [Makefile:1-2]\n```")
    assert validate.support(body, CITED) == []


def test_support_never_quotes_cited_lines():
    warnings = validate.support("Kittens chase laser pointers everywhere [src/app/main.py:4-6].", CITED)
    assert len(warnings) == 1 and "Converter" not in warnings[0] and "upper" not in warnings[0]


# ---------- write_doc integration ----------

def test_write_doc_rejects_broken_diagram(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    r = pk.write_doc(pack, "architecture", "Arch", "Flow [src/app/main.py:4-6].\n\n" + _mmd("grpah TD", "A-->B"))
    assert not r["ok"] and r["diagram_errors"] and r["diagram_errors"][0] in r["citation_errors"]
    assert not pk.doc_path(pack, "architecture").exists()


def test_write_doc_returns_warnings_and_saves(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    body = ("The Converter class converts paths [src/app/main.py:4-6].\n\n"
            "Database migrations run nightly on the cluster [Makefile:1-2].\n\n"
            + _mmd("graph TD", "a[src/app/main.py] --> b(src/missing.py)"))
    r = pk.write_doc(pack, "architecture", "Arch", body)
    assert r["ok"] and r["citation_errors"] == [] and r["diagram_errors"] == [] and r["redacted_lines"] == 0
    assert r["diagram_warnings"] == ["mermaid block 1: node path src/missing.py is not a scanned file or folder"]
    assert len(r["support_warnings"]) == 1 and "Database migrations" in r["support_warnings"][0]
    assert pk.doc_path(pack, "architecture").is_file()


def test_write_doc_without_repository_saves_without_anchors(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    (pack / "repo_path.json").unlink()
    r = pk.write_doc(pack, "ops", "Run", "Install with pip [Makefile:1-2].")
    assert r["ok"] and r["support_warnings"] == []
    meta, _ = pk.read_document(pk.doc_path(pack, "ops"))
    assert "anchors" not in meta
    assert "anchors" not in next(d for d in pk.load_manifest(pack)["documents"] if d["id"] == "ops")
