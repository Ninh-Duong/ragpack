import json

import pytest

from ragpack import cli, index, tokens
from ragpack import pack as pk
from ragpack.paths import pack_dir_for


@pytest.fixture(autouse=True)
def fresh_tokenizer_cache():
    tokens._cache.clear()
    yield
    tokens._cache.clear()


def _tiny_tokenizer(assets):
    """A word-level tokenizer.json, so the tokenizer path is tested without the model asset."""
    tk = pytest.importorskip("tokenizers")
    tok = tk.Tokenizer(tk.models.WordLevel({"[UNK]": 0, "hello": 1, "world": 2}, unk_token="[UNK]"))
    tok.pre_tokenizer = tk.pre_tokenizers.Whitespace()
    folder = assets / "models" / "models--x" / "snapshots" / "abc"
    folder.mkdir(parents=True)
    tok.save(str(folder / "tokenizer.json"))


def test_estimate_without_assets():
    assert tokens.method() == tokens.ESTIMATE_NAME
    assert tokens.count("") == 0
    assert tokens.count("abcde") == 2
    assert tokens.truncate("a" * 40, 3) == "a" * 12


def test_bundled_tokenizer_used_when_present(tmp_path, monkeypatch):
    assets = tmp_path / "assets"
    _tiny_tokenizer(assets)
    monkeypatch.setenv("RAGPACK_ASSETS", str(assets))
    assert tokens.method() == tokens.TOKENIZER_NAME
    assert tokens.count("hello world hello") == 3
    assert tokens.truncate("hello world hello", 2) == "hello world"


def test_broken_tokenizer_falls_back(tmp_path, monkeypatch):
    folder = tmp_path / "assets" / "models" / "m"
    folder.mkdir(parents=True)
    (folder / "tokenizer.json").write_text("not json", encoding="utf-8")
    monkeypatch.setenv("RAGPACK_ASSETS", str(tmp_path / "assets"))
    assert tokens.method() == tokens.ESTIMATE_NAME
    assert tokens.count("abcd") == 1


def _pack(repo):
    pk.scan(repo, "quick")
    pack = pack_dir_for(repo)
    body = "## Run\n\nInstall with make install [Makefile:1-2].\n\n## Test\n\nRun pytest [Makefile:7-8]."
    pk.write_doc(pack, "ops", "Run", body)
    index.build(pack)
    return pack


def test_tokens_in_frontmatter_chunks_llms_and_manifest(sample_repo):
    pack = _pack(sample_repo)
    meta, body = pk.read_document(pk.doc_path(pack, "ops"))
    assert meta["tokens"] == tokens.count(body.strip()) > 0
    assert pk.read_document(pk.doc_path(pack, "tree"))[0]["tokens"] > 0
    chunks = index.load_chunks(pack)
    assert chunks and all(c["tokens"] == tokens.count(c["text"]) for c in chunks)
    llms = (pack / "llms.txt").read_text(encoding="utf-8")
    assert f"(docs/ops.md): {meta['tokens']} tokens" in llms
    full = (pack / "llms-full.txt").read_text(encoding="utf-8")
    assert f"[llms-full.txt](llms-full.txt), {tokens.count(full)} tokens" in llms
    assert pk.load_manifest(pack)["tokenizer"] == tokens.ESTIMATE_NAME


def test_format_1_1_document_without_tokens_still_indexes(sample_repo):
    pack = _pack(sample_repo)
    p = pk.doc_path(pack, "ops")
    meta, body = pk.read_document(p)
    del meta["tokens"]
    p.write_text(f"---\n{json.dumps(meta)}\n---\n{body}", encoding="utf-8")
    index.build(pack)
    assert "(docs/ops.md): " in (pack / "llms.txt").read_text(encoding="utf-8")


def test_budget_hits():
    hits = [{"text": "a" * 40}, {"text": "b" * 40}, {"text": "c" * 40}]
    assert [h["tokens"] for h in tokens.budget_hits(hits)] == [10, 10, 10]
    kept = tokens.budget_hits(hits, 25)
    assert len(kept) == 2 and sum(h["tokens"] for h in kept) <= 25 and "truncated" not in kept[0]
    cut = tokens.budget_hits(hits, 4)
    assert len(cut) == 1 and cut[0]["truncated"] and cut[0]["tokens"] <= 4
    with pytest.raises(ValueError):
        tokens.budget_hits(hits, 0)


def test_fit_lines():
    text = "\n".join(f"{i}: " + "x" * 10 for i in range(1, 11))  # each line ~4 tokens
    out = tokens.fit_lines(text, 10)
    assert out.splitlines()[:2] == ["1: xxxxxxxxxx", "2: xxxxxxxxxx"]
    assert out.splitlines()[-1].endswith("continue with start=3")
    assert tokens.fit_lines(text, 1000) == text
    assert tokens.fit_lines(text) == text
    one = tokens.fit_lines("1: " + "y" * 100 + "\n2: z", 5)
    assert one.splitlines()[0] == ("1: " + "y" * 100)[:20] and one.endswith("start=2")
    with pytest.raises(ValueError):
        tokens.fit_lines(text, -1)


def test_cli_query_max_tokens(sample_repo, capsys):
    pack = _pack(sample_repo)
    assert cli.main(["query", str(pack), "make install pytest", "-k", "5", "--max-tokens", "30", "--json"]) == 0
    hits = json.loads(capsys.readouterr().out)
    assert hits and sum(h["tokens"] for h in hits) <= 30
    assert cli.main(["query", str(pack), "make", "--max-tokens", "0", "--json"]) == 1


def test_mcp_read_file_and_query_budgets(sample_repo):
    import asyncio

    from ragpack import mcp_server
    pack = _pack(sample_repo)
    text = mcp_server.read_file(str(pack), "src/app/main.py", max_tokens=8)
    assert text.startswith("1: import sys") and "continue with start=" in text
    hits = json.loads(mcp_server.query(str(pack), "make install", 5, max_tokens=20))
    assert sum(h["tokens"] for h in hits) <= 20
    tools = {t.name: t for t in asyncio.run(mcp_server.server.list_tools())}
    assert "max_tokens" in json.dumps(tools["query"].input_schema)
    assert "max_tokens" in json.dumps(tools["read_file"].input_schema)
