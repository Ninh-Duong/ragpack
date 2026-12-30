"""Feature 015: code chunks, words of any language, search over several queries, and who uses what (AC-2)."""

import json
import subprocess

import pytest

from ragpack import index, search
from ragpack import pack as pk


def _commit(repo):
    user = ["-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    for args in (["init", "-q"], ["add", "-A"], [*user, "commit", "-qm", "x"]):
        subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True)


@pytest.fixture
def shop(tmp_path):
    """A small shop: SQL tables and procedures in two databases, Python code, a Vietnamese document."""
    repo = tmp_path / "shop"
    files = {
        "db/sales/tables/Orders.sql": "CREATE TABLE dbo.Orders (\n  Id INT,\n  DiscountRate DECIMAL(5,2)\n);\n",
        "db/sales/procs/CloseOrder.sql": "CREATE PROCEDURE dbo.CloseOrder @Id INT AS\nBEGIN\n"
                                         "  UPDATE dbo.Orders SET Closed = 1\nEND\n",
        "db/hr/tables/Staff.sql": "CREATE TABLE dbo.Staff (\n  Id INT,\n  Mail NVARCHAR(100)\n);\n",
        "app/billing.py": "def charge(order):\n    '''Take the money.'''\n    return order.total\n\n\n"
                          "def refund(order):\n    return -order.total\n",
        "app/main.py": "from app import billing\n\nOWNER = 'jane.doe@corp-mail.io'\nbilling.charge(None)\n",
        "docs/login.md": "# Đăng nhập\n\nNgười dùng nhập mật khẩu rồi bấm nút.\n",
    }
    for path, text in files.items():
        (repo / path).parent.mkdir(parents=True, exist_ok=True)
        (repo / path).write_text(text, encoding="utf-8")
    _commit(repo)
    pack = tmp_path / "pack"
    pk.scan(repo, "quick", pack)
    return repo, pack


def _files(hits):
    return [h["citations"][0].split(":")[0] for h in hits]


def test_decomposed_words_and_empty_names(shop):
    import unicodedata
    assert search._key_words(unicodedata.normalize("NFD", "đơn")) == "đơn"
    with pytest.raises(ValueError, match="empty"):
        search.related(shop, " ")


def test_words_of_any_language_with_and_without_accents():
    assert index.tokens("getUserName redacted") == ["get", "user", "name", "redact"]  # as before
    assert {"đăng", "dang", "nhập", "nhap"} <= set(index.tokens("Đăng nhập"))
    assert index.tokens("ĐĂNG") == index.tokens("đăng") == index.tokens("đa\u0306ng")  # composed or not


def test_code_is_found_by_its_body_with_its_lines(shop):
    hit = search.search(shop[1], ["DiscountRate"], kind="code")[0]
    assert hit["citations"] == ["db/sales/tables/Orders.sql:1-4"] and "table dbo.Orders" in hit["text"]
    assert hit["status"] == "current" and hit["via"] == "match" and hit["tokens"] > 0


def test_vietnamese_is_found_without_accents(shop):
    assert _files(search.search(shop[1], ["dang nhap mat khau"]))[0] == "docs/login.md"


def test_personal_data_is_not_in_the_code_index(shop):
    text = (shop[1] / search.CODE_FILE).read_text(encoding="utf-8")
    assert "jane.doe" not in text and "<email>" in text


def test_neighbours_of_the_first_hits_are_added(shop):
    hits = search.search(shop[1], ["table Orders DiscountRate"], kind="code", k=1)
    assert [h["via"] for h in hits] == ["match", "neighbour of db/sales/tables/Orders.sql"]
    assert _files(hits)[1] == "db/sales/procs/CloseOrder.sql"


def test_kind_module_and_budget_limit_a_search(shop):
    _, pack = shop
    assert all(h["chunk_id"].startswith("file:") for h in search.search(pack, ["order"], kind="files", k=1))
    assert set(_files(search.search(pack, ["order id"], module="app"))) <= {"app/billing.py", "app/main.py"}
    assert sum(h["tokens"] for h in search.search(pack, ["order id"], max_tokens=60)) <= 60
    assert search.search(pack, ["  "]) == []
    with pytest.raises(ValueError, match="kind must be"):
        search.search(pack, ["x"], kind="web")


def test_a_file_changed_since_the_scan_is_marked(shop):
    repo, pack = shop
    (repo / "app/billing.py").write_text("x = 1\n", encoding="utf-8")
    assert search.search(pack, ["refund"], kind="code")[0]["status"] == "stale"


def test_unchanged_files_keep_their_chunks_and_changed_ones_wait_for_a_scan(shop, monkeypatch):
    repo, pack = shop
    before = (pack / search.CODE_FILE).read_bytes()
    (repo / "app/billing.py").write_text("def other():\n    pass\n", encoding="utf-8")
    monkeypatch.setattr(search, "_file_line", lambda *a: pytest.fail("read again"))
    index.build(pack)
    assert (pack / search.CODE_FILE).read_bytes() == before
    monkeypatch.undo()
    pk.scan(repo, "quick", pack)
    assert "def other" in (pack / search.CODE_FILE).read_text(encoding="utf-8")


def test_related_names_definition_and_users(shop):
    _, pack = shop
    r = search.related(pack, "[dbo].[Orders]")
    assert r["defined_in"] == [{"path": "db/sales/tables/Orders.sql", "lines": [1, 4], "kind": "table", "certain": True}]
    assert r["used_by"] == [{"path": "db/sales/procs/CloseOrder.sql", "lines": [3, 3], "certain": True}]
    used = search.related(pack, "app/billing.py")["used_by"]
    assert used == [{"path": "app/main.py", "lines": [1, 1], "certain": True}]
    assert search.related(pack, "Nothing") == {"name": "Nothing", "defined_in": [], "uses": [], "used_by": []}


def test_long_files_are_cut_at_objects_and_then_by_size():
    lines = [f"line {i} " + "x" * 90 for i in range(1, 61)]
    symbols = [{"name": "big", "kind": "function", "line_start": 11, "line_end": 60}]
    cuts = search._cuts(lines, symbols)
    assert cuts[0] == (1, 10) and cuts[1][0] == 11 and cuts[-1][1] == 60
    assert all(b == c + 1 for (_, c), (b, _) in zip(cuts, cuts[1:], strict=False))
    assert all(sum(len(x) + 1 for x in lines[a - 1:b]) <= search.CHUNK_CHARS for a, b in cuts)
    assert search._section(symbols, *cuts[-1]) == "function big"


def test_one_endless_line_is_shortened(tmp_path):
    (tmp_path / "a.js").write_text("a" * 50_000, encoding="utf-8")
    entry = {"path": "a.js", "symbols": []}
    import hashlib
    line = search._file_line(tmp_path, entry, hashlib.sha256(b"a" * 50_000).hexdigest(), [])
    assert len(line["chunks"]) == 1 and len(line["chunks"][0][3]) == search.MAX_LINE


def test_an_old_pack_without_code_still_answers(shop):
    _, pack = shop
    (pack / search.CODE_FILE).unlink()
    assert "app/billing.py" in _files(search.search(pack, ["billing"]))
    assert search.related(pack, "Orders")["defined_in"]


def test_code_stays_out_of_copies_and_write_back(shop, tmp_path):
    from ragpack import storage, writeback
    repo, pack = shop
    assert not any(p.endswith(search.CODE_FILE) for p in writeback.pack_files(pack))
    assert search.CODE_FILE in storage.FILES and search.CODE_FILE in storage.LOCAL_ONLY


def test_line_separators_inside_code_do_not_break_the_file(tmp_path, shop):
    repo, pack = shop
    (repo / "app/odd.py").write_text("ODD = 'a\u2028b'\nNEXT = 2\n", encoding="utf-8", newline="\n")
    _commit(repo)
    pk.scan(repo, "quick", pack)
    assert json.loads(next(line for line in (pack / search.CODE_FILE).read_text(encoding="utf-8").split("\n")
                           if "odd.py" in line))["chunks"][0][:2] == [1, 2]
