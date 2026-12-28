"""Feature 015, foundation: modules of large folders, the SQL graph, masking of personal data, UTF-16 files."""

import subprocess

import pytest

from ragpack import codemap, graph, sql
from ragpack import pack as pk
from ragpack.redact import clean, mask_personal, redact_value


def _entry(path, text):
    return codemap.entry_from_text(path, text)


# ---------- modules ----------

def test_a_small_repository_keeps_its_modules():
    paths = [f"Codes/a{i % 5}/{i}.sql" for i in range(codemap.MODULE_FILES)]
    assert set(codemap.modules_of(paths)) == {"Codes"}


def test_a_large_folder_is_split_and_every_file_finds_its_module():
    paths = [f"Codes/Shop/Tables/{i}.sql" for i in range(150)] + [f"Codes/Shop/Views/{i}.sql" for i in range(150)]
    paths += [f"Codes/Crm/{i}.sql" for i in range(20)] + ["Codes/readme.md", "top.md"]
    modules = codemap.modules_of(paths)
    assert {k: len(v) for k, v in modules.items()} == {
        "Codes/Shop/Tables": 150, "Codes/Shop/Views": 150, "Codes/Crm": 20, "Codes": 1, "(root)": 1}
    assert all(codemap.module_of(p, modules) == name for name, files in modules.items() for p in files)
    assert codemap.module_of("Codes/New/x.sql", modules) == "Codes"  # a folder added after the scan


def test_a_lone_subfolder_is_passed_over_and_splitting_ends():
    paths = [f"a/b/{'cd'[i % 2]}/{i}.sql" for i in range(300)]
    assert set(codemap.modules_of(paths)) == {"a/b/c", "a/b/d"}
    deep = [f"a/{i % 2}/{i % 4}/{i % 8}/{i % 16}/{i}.sql" for i in range(8000)]
    assert {name.count("/") for name in codemap.modules_of(deep)} == {codemap.MODULE_SPLITS}
    flat = [f"a/{i}.sql" for i in range(300)] + ["a/b/x.sql"]
    assert set(codemap.modules_of(flat)) == {"a"}


def test_old_module_names_still_decide_without_a_code_map():
    assert codemap.module_of("src/app/x.py") == "src/app" == codemap.module_of("src/app/x.py", {"src/app"})


# ---------- SQL ----------

PROCEDURE = """-- Uses [Old].[dbo].[Gone]
CREATE OR ALTER PROCEDURE [dbo].[CloseOrder] @Id int
AS
/* JOIN Ghost */
WITH recent AS (SELECT * FROM [Shop].[dbo].[Orders])
SELECT * FROM recent r JOIN dbo.Customer c ON c.Id = r.CustomerId
CROSS APPLY dbo.fnTax(r.Total) t
DROP TABLE #temp
EXEC @rc = dbo.Notify @Id
GO
CREATE VIEW OpenOrders AS SELECT 1 AS x FROM Orders
"""


def test_symbols_have_their_lines_and_names_leave_out_what_is_local():
    symbols, names = sql.parse(PROCEDURE)
    assert [(s["kind"], s["name"], s["line_start"], s["line_end"]) for s in symbols] == [
        ("procedure", "dbo.CloseOrder", 2, 9), ("view", "OpenOrders", 11, 11)]
    assert {"Shop.dbo.Orders", "dbo.Customer", "dbo.fnTax", "dbo.Notify", "Orders"} <= set(names)
    assert not {"recent", "Old.dbo.Gone", "Ghost"} & set(names)


def test_a_file_without_definitions_and_an_empty_one():
    assert sql.parse("SELECT * FROM a") == ([], ["a"]) and sql.parse("") == ([], [])


def _resolved(*files):
    entries = [_entry(path, text) for path, text in files]
    graph.resolve(entries)
    return {e["path"]: (e["imports"], e.get("inferred_imports", [])) for e in entries}


def test_names_go_to_the_file_that_creates_the_table():
    links = _resolved(("db/1.sql", "CREATE TABLE Users (Id int)"), ("db/2.sql", "ALTER TABLE [Users] ADD Age int"),
                      ("db/3.sql", "CREATE VIEW V AS SELECT * FROM users"), ("db/4.sql", "SELECT * FROM __History"),
                      ("db/5.sql", "CREATE TABLE __History (Id int)"))
    assert links["db/2.sql"] == (["db/1.sql"], []) == links["db/3.sql"]
    assert links["db/1.sql"] == ([], []) == links["db/4.sql"]


def test_equal_names_go_to_the_named_or_the_same_database():
    table = "CREATE TABLE dbo.Users (Id int)"
    links = _resolved(("dbs/Shop/t.sql", table), ("dbs/Crm/t.sql", table),
                      ("dbs/Crm/p.sql", "CREATE PROC p AS SELECT * FROM Users"),
                      ("dbs/Crm/q.sql", "CREATE PROC q AS SELECT * FROM [Shop].dbo.Users"),
                      ("other/r.sql", "SELECT * FROM Users"), ("other/s.sql", "SELECT * FROM audit.Users"))
    assert links["dbs/Crm/p.sql"] == (["dbs/Crm/t.sql"], [])
    assert links["dbs/Crm/q.sql"] == (["dbs/Shop/t.sql"], [])
    assert links["other/r.sql"] == (["dbs/Shop/t.sql"], ["dbs/Shop/t.sql"])  # a guess, and marked as one
    assert links["other/s.sql"] == ([], [])


def test_rows_are_data_and_a_long_procedure_is_code():
    rows = "INSERT INTO T (a) VALUES (1)\nGO\n" * 10
    long = "CREATE PROCEDURE p AS\n" + "SELECT a, b, c FROM t WHERE a = 1\n" * 2000
    assert _entry("db/seed.sql", rows)["role"] == "data"
    assert _entry("db/p.sql", long)["role"] == "source"


@pytest.mark.parametrize("text", ["'" * 50_001, "/*" * 50_000, "CREATE TABLE " * 20_000, "[" * 50_000, "a." * 50_000,
                                  "WITH a (" * 20_000, "FROM " + " " * 100_000 + "."])
def test_hostile_sql_does_not_hang(text):
    import time
    start = time.monotonic()
    sql.parse(text)
    sql.mostly_inserts(text)
    assert time.monotonic() - start < 5


# ---------- personal data ----------

@pytest.mark.parametrize("text,masked", [
    ("mail ann.lee@shop.co now", "mail <email> now"), ("N'0912345678',", "N'<phone>',"),
    ("+84 912 345 678", "<phone>"), ("call (02) 9123 4567", "call <phone>"), ("0412 345 678", "<phone>")])
def test_addresses_and_numbers_are_masked(text, masked):
    assert mask_personal(text) == masked == clean(text) == redact_value({"a": [text]})["a"][0]


@pytest.mark.parametrize("text", [
    "git@github.com:a/b.git", "lodash@4.17.21", "user@example.com", "a@b.test", "@app.route", "2026-12-28 10:20:30",
    "20210322071336_Initial", "0123456789", "x = 0912", "id 1234567890", "+ 100 200 300", "12: 0x0912345678", "1.0912345678"])
def test_code_that_looks_similar_stays(text):
    assert mask_personal(text) == text


def test_utf16_files_are_read_and_personal_data_never_leaves(tmp_path, monkeypatch):
    monkeypatch.setenv("RAGPACK_HOME", str(tmp_path / "home"))
    repo = tmp_path / "shop"
    repo.mkdir()
    (repo / "t.sql").write_bytes("CREATE TABLE Café (\r\n  Id int, -- ask ann@shop.co\r\n)\r\n".encode("utf-16"))
    for args in (["init", "-q"], ["add", "."]):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    pack = pk.Path(pk.scan(repo, "quick")["pack"])
    entry = pk.load_json(pack, "codemap.json")["files"][0]
    assert entry["lines"] == 3 and entry["symbols"][0]["kind"] == "table"
    assert pk.read_file(pack, "t.sql").split("\n")[1] == "2:   Id int, -- ask <email>"
    assert not [p for p in pack.rglob("*") if p.is_file() and b"ann@shop.co" in p.read_bytes()]


def test_a_path_with_spaces_can_be_cited():
    lines = {"db/Create Table.sql": 9}
    _, cites, errors, _ = pk.check_citations("Made here [db/Create Table.sql:2-4]. See [the notes in a/b.md] and [any words].",
                                              lines)
    assert cites == ["db/Create Table.sql:2-4"] and errors == []
    assert pk.check_citations("Made here [db/Other Table.sql:2].", lines)[2]
