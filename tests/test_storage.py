"""Pack storage (feature 011): size, copy and deletion with real files; nothing outside a pack is touched."""

import asyncio
import json
import os
import subprocess
from pathlib import Path

import pytest

from ragpack import cli, index, jsonio, registry, storage
from ragpack import pack as pk
from ragpack.paths import pack_dir_for, resolve_pack
from ragpack.redact import ABS_PATH

LOCAL = "\\".join(["C:", "Users", "someone", "x.py"])  # built at run time: no literal local path here
WINDOWS_ONLY = pytest.mark.skipif(os.name != "nt", reason="open files block deletion only on Windows")


@pytest.fixture(autouse=True)
def quick_retries(monkeypatch):
    monkeypatch.setattr(storage, "RETRY_SECONDS", 0.3)


@pytest.fixture
def pack(sample_repo) -> Path:
    return Path(pk.scan(sample_repo, "quick")["pack"])


@pytest.fixture
def outside(sample_repo, tmp_path) -> Path:
    """A pack in a folder of the user, next to files of the user."""
    out = tmp_path / "mine"
    (out / "docs").mkdir(parents=True)
    (out / "notes.txt").write_text("mine", encoding="utf-8")
    (out / "docs" / "own.md").write_text("mine", encoding="utf-8")
    pk.scan(sample_repo, "quick", out)
    pk.write_doc(out, "ops", "Run", "Run it [Makefile:4-5].")
    return out


@pytest.fixture
def dest(tmp_path) -> Path:
    (tmp_path / "copies").mkdir()
    return tmp_path / "copies"


def link(path: Path, target: Path) -> None:
    if os.name == "nt":
        ok = subprocess.run(["cmd", "/c", "mklink", "/J", str(path), str(target)], capture_output=True).returncode == 0
    else:
        path.symlink_to(target, target_is_directory=True)
        ok = True
    if not ok:
        pytest.skip("links cannot be created here")


def tree(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def run(capsys, *args) -> tuple[int, dict]:
    code = cli.main([*map(str, args), "--json"])
    return code, json.loads(capsys.readouterr().out)


def set_ids(pack: Path, ids: list[str]) -> None:
    manifest = pk.load_manifest(pack)
    manifest["documents"] += [{"id": i, "status": "written", "citations": []} for i in ids]
    pk.save_manifest(pack, manifest)


# ---------- size and overview ----------

def test_info_and_overview(pack, isolated_home):
    p = storage.info(pack)
    assert p["bytes"] == sum(f.stat().st_size for f in pack.rglob("*") if f.is_file())
    assert (p["repo"], p["listed"]) == ("demo", True) and not (p["unfinished"] or p["outside"] or p["damaged"])
    assert p["documents"]["written"] == 2 and p["documents"]["pending"] >= 4
    o = storage.overview()
    assert o["data_dir"] == str(isolated_home) and o["bytes"] > p["bytes"]
    assert o["packs"] == [p] and o["missing"] == []


def test_overview_of_an_empty_data_folder(isolated_home):
    assert storage.overview() == {"data_dir": str(isolated_home), "bytes": 0, "packs": [], "missing": []}
    assert not isolated_home.exists()


def test_overview_lists_forgotten_outside_and_missing(pack, outside, sample_repo):
    entries = registry.load()  # the second scan replaced the entry of the first
    assert [Path(e["pack"]) for e in entries] == [outside]
    jsonio.write_json(registry._file(), [*entries, {**entries[0], "path": "gone", "name": "gone", "pack": str(pack) + "x"}])
    o = storage.overview()
    assert {p["pack"]: p["listed"] for p in o["packs"]} == {str(pack): False, str(outside): True}
    assert {p["pack"]: p["outside"] for p in o["packs"]} == {str(pack): False, str(outside): True}
    assert [(m["name"], m["exists"]) for m in o["missing"]] == [("gone", False)]
    own = next(p["bytes"] for p in o["packs"] if p["listed"])
    assert own == sum(f.stat().st_size for f in outside.rglob("*") if f.is_file()) - 2 * len("mine")
    (outside / "manifest.json").write_text("{", encoding="utf-8")
    assert [(m["name"], m["exists"]) for m in storage.overview()["missing"]] == [("demo", True), ("gone", False)]


def test_size_ignores_links(pack, tmp_path):
    before = storage.info(pack)["bytes"]
    (tmp_path / "big").mkdir()
    (tmp_path / "big" / "file").write_bytes(b"x" * 5000)
    link(pack / "linked", tmp_path / "big")
    assert storage.info(pack)["bytes"] == before


def test_repos_measures_nothing(pack, monkeypatch):
    monkeypatch.setattr(storage, "_size", lambda p: pytest.fail("size computed"))
    assert len(registry.list_repos()) == 1


def test_relative_out_folder_is_recorded_in_full(sample_repo, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pk.scan(sample_repo, "quick", Path("rel"))
    assert registry.load()[0]["pack"] == str(tmp_path / "rel")
    assert storage.locate(sample_repo) == tmp_path / "rel"


# ---------- delete ----------

def test_delete_pack_of_the_data_folder(pack, sample_repo):
    size, repo = storage.info(pack)["bytes"], tree(sample_repo)
    r = storage.delete(sample_repo)
    assert r["deleted"] is True and r["bytes"] >= size
    assert not list(pack.parent.iterdir()) and registry.load() == []
    assert tree(sample_repo) == repo


@WINDOWS_ONLY
def test_open_file_keeps_the_pack_whole(pack, sample_repo, capsys):
    before = tree(pack).keys()
    with open(pack / "docs" / "tree.md", encoding="utf-8"):
        code, out = run(capsys, "delete", pack, "--yes")
        assert code == 1 and "nothing was deleted" in out["error"] and "using the folder" in out["error"]
        assert out["left"] == []
        assert before <= tree(pack).keys() and len(registry.load()) == 1
        code, out = run(capsys, "repos", "--remove", sample_repo, "--delete-pack")
        assert code == 1 and "nothing was deleted" in out["error"] and len(registry.load()) == 1
    assert registry.remove(str(sample_repo), True) == {"removed": True, "pack_deleted": True}
    assert not pack.exists() and registry.load() == []


@WINDOWS_ONLY
def test_file_opened_during_the_deletion_is_reported(pack, sample_repo, monkeypatch):
    aside = pack.with_name(pack.name + storage.DELETING)
    real, handles = storage._remove_tree, []

    def busy(folder):
        handles.append(open(folder / "docs" / "tree.md", encoding="utf-8"))
        return real(folder)

    try:
        with monkeypatch.context() as m, pytest.raises(storage.DeleteError, match="not everything was deleted") as e:
            m.setattr(storage, "_remove_tree", busy)
            storage.delete(pack)
        assert e.value.left == ["docs/tree.md"] and str(aside) in str(e.value)
    finally:
        handles[0].close()
    assert len(registry.load()) == 1
    [p] = storage.overview()["packs"]
    assert p["pack"] == str(aside) and p["unfinished"] and p["documents"] == {} and p["repo"] == "demo"
    assert registry.remove(str(sample_repo), True)["pack_deleted"] is True  # the retry removes the rest
    assert not aside.exists() and registry.load() == []


def test_read_only_files_are_deleted(pack):
    (pack / "docs" / "tree.md").chmod(0o444)
    storage.delete(pack)
    assert not list(pack.parent.iterdir())


def test_unfinished_leftovers(pack, sample_repo):
    old = pack.with_name(pack.name + storage.DELETING)
    old.mkdir()
    (old / "vectors.npy").write_bytes(b"1")
    [left] = [p for p in storage.overview()["packs"] if p["unfinished"]]
    assert left["pack"] == str(old) and not left["listed"]
    storage.delete(old)
    assert not old.exists() and pack.is_dir() and len(registry.load()) == 1  # the live pack stays listed
    old.mkdir()
    storage.delete(pack)  # a leftover in the way does not matter
    assert not pack.exists() and old.is_dir()
    assert storage.locate(sample_repo) == old


def test_folder_without_manifest_only_inside_the_data_folder(pack, tmp_path):
    broken = pack.parent / "broken-0123abcd"
    broken.mkdir()
    assert storage.info(broken)["damaged"] and not storage.info(broken)["unfinished"] and storage.info(broken)["repo"] == "broken"
    storage.delete(broken)
    assert not broken.exists()
    other = tmp_path / "other.deleting"
    other.mkdir()
    for path in (other, pack.parent, pack.parent.parent, pack / "docs"):
        with pytest.raises(FileNotFoundError, match="no pack found"):
            storage.delete(path)
        with pytest.raises(storage.DeleteError):
            storage.delete_data(path)
    assert other.is_dir() and pack.is_dir()


def test_foreign_manifest_is_not_a_pack(sample_repo):
    """A browser extension has a manifest.json at its root."""
    (sample_repo / "manifest.json").write_text('{"manifest_version": 3, "name": "demo"}', encoding="utf-8")
    with pytest.raises(FileNotFoundError):
        storage.delete(sample_repo)
    pack = Path(pk.scan(sample_repo, "quick")["pack"])
    assert storage.locate(sample_repo) == pack
    storage.delete(sample_repo)
    assert (sample_repo / "manifest.json").is_file() and not pack.exists()


def test_files_of_the_user_survive(outside):
    (outside / "docs" / "usage.md").write_text("my own page, that document is not written", encoding="utf-8")
    (outside / "manifest.json.1.2.tmp").write_text("{}", encoding="utf-8")
    (outside / "my.lock").write_text("", encoding="utf-8")
    r = storage.delete(outside)
    assert tree(outside).keys() == {"notes.txt", "docs/own.md", "docs/usage.md", "my.lock"}
    assert r["deleted"] and r["bytes"] > 0 and r["kept"] == ["docs", "my.lock", "notes.txt"]
    assert registry.load() == []


def test_outside_folder_goes_when_it_is_empty(sample_repo, tmp_path):
    pk.scan(sample_repo, "quick", tmp_path / "only")
    assert "kept" not in storage.delete(tmp_path / "only")
    assert not (tmp_path / "only").exists() and tmp_path.is_dir()


@WINDOWS_ONLY
def test_open_file_outside_deletes_nothing(outside):
    before = tree(outside).keys()
    with open(outside / "docs" / "ops.md", encoding="utf-8"):
        with pytest.raises(storage.DeleteError, match="nothing was deleted"):
            storage.delete(outside)
    assert before <= tree(outside).keys() and len(registry.load()) == 1


def test_crafted_ids_do_not_escape(outside, tmp_path):
    header = '---\n{"id": "%s"}\n---\nx\n'
    victim = tmp_path / "victim.md"
    ids = ["../../victim", "../../victim".replace("/", "\\"), str(tmp_path / "victim"),
           "modules/../../../victim", "", ".", "docs/", "a:b"]
    victim.write_text(header % ids[0], encoding="utf-8")
    set_ids(outside, ids)
    for i in ids:
        victim.write_text(header % i.replace("\\", "\\\\"), encoding="utf-8")
        assert storage._document(outside, i) is None
    storage.delete(outside)
    assert victim.is_file() and (outside / "notes.txt").is_file()


def test_link_inside_is_not_followed(outside, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    page = target / "x.md"
    page.write_text('---\n{"id": "linked/x"}\n---\nx\n', encoding="utf-8")
    link(outside / "docs" / "linked", target)
    set_ids(outside, ["linked/x"])
    storage.delete(outside)
    assert page.is_file()


def test_link_in_a_pack_of_the_data_folder(pack, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    (target / "keep.txt").write_text("x", encoding="utf-8")
    link(pack / "docs" / "linked", target)
    storage.delete(pack)
    assert not pack.exists() and (target / "keep.txt").is_file()


@pytest.mark.parametrize("place", ["data", "elsewhere"])
def test_linked_pack_is_refused(pack, outside, tmp_path, place):
    alias = pack.with_name("alias-0123abcd") if place == "data" else tmp_path / "alias"
    link(alias, outside)
    before = tree(outside)
    with pytest.raises(storage.DeleteError, match="link to another folder"):
        storage.delete(alias)
    assert tree(outside) == before


def test_refused_while_another_run_works(pack, dest, capsys):
    with pk.run_lock(pack):
        code, out = run(capsys, "delete", pack, "--yes")
        assert code == 1 and "another run" in out["error"] and pack.is_dir()
        code, out = run(capsys, "copy", pack, dest)
        assert code == 1 and "another run" in out["error"]
        with pytest.raises(ValueError, match="another run"):
            registry.remove(registry.load()[0]["path"], True)
    assert not list(dest.iterdir()) and len(registry.load()) == 1


def test_remove_when_the_data_is_gone(pack, sample_repo):
    storage.delete_data(pack)
    assert storage.overview()["missing"][0]["pack"] == str(pack)
    assert registry.remove(str(sample_repo), True) == {"removed": True, "pack_deleted": False}
    with pytest.raises(ValueError, match="not in the repository list"):
        registry.remove(str(sample_repo), True)


def test_relative_entry_is_never_deleted(pack, sample_repo, monkeypatch):
    entry = registry.load()[0]
    jsonio.write_json(registry._file(), [{**entry, "pack": pack.name}])
    monkeypatch.chdir(pack.parent)
    with pytest.raises(storage.DeleteError, match="no full path"):
        registry.remove(str(sample_repo), True)
    assert pack.is_dir() and storage.overview()["missing"][0]["pack"] == pack.name


# ---------- copy ----------

def test_copy_everything(pack, sample_repo, dest):
    pk.write_doc(pack, "ops", "Run", "Run the converter [Makefile:4-5].")
    index.build(pack)
    (pack / "eval").mkdir()
    (pack / "eval" / "draft.json").write_text("[]", encoding="utf-8")
    (pack / "eval" / "report.json").write_text('{"score": 1}', encoding="utf-8")
    (pack / "findings.json.1.2.tmp").write_text("{}", encoding="utf-8")
    findings = pk.load_json(pack, "findings.json") + [{"message": f"in {sample_repo}", LOCAL: LOCAL}]
    jsonio.write_json(pack / "findings.json", findings)
    before = tree(pack)
    r = storage.copy(sample_repo, dest)
    out = Path(r["path"])
    assert out == dest / "demo-ragpack" and tree(pack) == before
    files = tree(out)
    dropped = {"repo_path.json", "eval/draft.json", "code.jsonl", "findings.json.1.2.tmp"}
    assert files.keys() == {n for n in before if n not in dropped and not n.endswith(".lock")}
    assert r["files"] == len(files) and r["bytes"] == sum(map(len, files.values()))
    assert r["not_written"] == storage.info(pack)["documents"]["pending"] and r["stale"] == 0
    assert files["codemap.json"] == before["codemap.json"]  # clean content is copied as it is
    for name, data in files.items():
        text = data.decode("utf-8")
        assert not ABS_PATH.search(text) and sample_repo.parent.name not in text, name
    assert "<local-path>" in json.loads(files["findings.json"])[-1]


def test_copied_pack_is_searchable(pack, dest):
    pk.write_doc(pack, "ops", "Run", "Run the converter [Makefile:4-5].")
    index.build(pack)
    out = Path(storage.copy(pack, dest)["path"])
    storage.delete(pack)
    assert resolve_pack(out) == out
    assert any(h["chunk_id"].startswith("ops#") for h in index.query(out, "run the converter"))


def test_copy_documents_only(pack, sample_repo, dest):
    pk.write_doc(pack, "ops", "Run [it]", "Run it [Makefile:4-5].")
    pk.write_doc(pack, "modules/src-app", "App", "The app [src/app/main.py].")
    index.build(pack)
    manifest = pk.load_manifest(pack)
    next(d for d in manifest["documents"] if d["id"] == "ops")["status"] = "stale"
    pk.save_manifest(pack, manifest)
    r = storage.copy(pack, dest, docs_only=True)
    out = Path(r["path"])
    files = {n: d.decode("utf-8") for n, d in tree(out).items()}
    assert files.keys() == {"README.md", "ops.md", "modules/src-app.md", "tree.md", "security.md", "llms-full.txt"}
    assert files["ops.md"].startswith("# Run [it]\n") and r["stale"] == 1
    page = files["README.md"]
    assert page.startswith("# demo\n") and manifest["revision"]["commit"][:12] in page and manifest["created_at"][:10] in page
    assert "- [Run \\[it\\]](ops.md) (out of date)" in page and "- [App](modules/src-app.md)\n" in page
    assert f"{r['not_written']} not written yet, 1 out of date" in page and "- overview" in page
    assert not any(str(sample_repo) in t or ABS_PATH.search(t) for t in files.values())


def test_copy_never_overwrites(pack, dest):
    (dest / "demo-ragpack").write_text("a file", encoding="utf-8")
    (dest / "demo-ragpack-2").mkdir()
    assert [Path(storage.copy(pack, dest, True)["path"]).name for _ in range(2)] == ["demo-ragpack-3", "demo-ragpack-4"]
    assert (dest / "demo-ragpack").read_text(encoding="utf-8") == "a file" and not list((dest / "demo-ragpack-2").iterdir())


@pytest.mark.parametrize(("name", "folder"), [("a/b:c", "a-b-c-ragpack"), ("..", "pack-ragpack"), ("dự án", "dự án-ragpack")])
def test_copy_name_fits_the_file_system(pack, dest, name, folder):
    manifest = pk.load_manifest(pack)
    manifest["repo"]["name"] = name
    pk.save_manifest(pack, manifest)
    assert Path(storage.copy(pack, dest, True)["path"]) == dest / folder


@pytest.mark.parametrize("docs_only", [True, False])
def test_failed_copy_leaves_nothing(pack, dest, monkeypatch, docs_only):
    real, calls = storage._write, []

    def full(path, data):
        calls.append(path)
        if len(calls) == 3:
            raise OSError(28, "No space left on device")
        real(path, data)

    with monkeypatch.context() as m, pytest.raises(ValueError, match="No space left"):  # undo() would drop RAGPACK_HOME
        m.setattr(storage, "_write", full)
        storage.copy(pack, dest, docs_only)
    assert len(calls) == 3 and not list(dest.iterdir())
    (pack / "codemap.json").write_text("{broken", encoding="utf-8")
    with pytest.raises(ValueError):
        storage.copy(pack, dest)
    assert not list(dest.iterdir())


def test_copy_destination_is_checked(pack, dest):
    for bad, reason in ((dest / "none", "not an existing folder"), (pack, "inside the pack"), (pack / "docs", "inside the pack"),
                        (pack.parent, "own data")):
        with pytest.raises(ValueError, match=reason):
            storage.copy(pack, bad)
    link(dest / "alias", pack)
    with pytest.raises(ValueError, match="inside the pack"):
        storage.copy(pack, dest / "alias")


def test_copy_of_an_unfinished_deletion_is_refused(pack, dest):
    os.rename(pack, pack.with_name(pack.name + storage.DELETING))
    with pytest.raises(ValueError, match="not a complete pack"):
        storage.copy(pack, dest)


# ---------- repositories and user folders are never deleted ----------

def refused(pack: Path, reason: str) -> None:
    before = tree(pack)
    with pytest.raises(storage.DeleteError, match=f"nothing was deleted.*{reason}"):
        storage.delete_data(pack)
    assert before.items() <= tree(pack).items()


def test_pack_folder_that_is_a_repository(outside):
    (outside / ".git").mkdir()
    refused(outside, "git repository")
    (outside / ".git").rmdir()
    jsonio.write_json(registry._file(), [{**registry.load()[0], "path": str(outside)}])
    refused(outside, "holds the repository")
    with pytest.raises(storage.DeleteError):
        registry.remove(str(outside), True)
    assert len(registry.load()) == 1


def test_pack_folder_that_contains_a_listed_repository(sample_repo, tmp_path):
    pk.scan(sample_repo, "quick", tmp_path)
    refused(tmp_path, "holds the repository")


def test_repository_inside_the_packs_folder(pack, sample_repo):
    clone = pack.parent / "demo-aaaaaaaa"
    os.rename(sample_repo, clone)
    refused(clone, "git repository")


def test_user_folder_inside_the_packs_folder(pack):
    mine = pack.parent / "holiday"
    mine.mkdir()
    (mine / "photo.txt").write_text("x", encoding="utf-8")
    assert storage.info(mine)["damaged"]
    refused(mine, "not a ragpack pack")
    (mine / "chunks.jsonl").write_text("", encoding="utf-8")
    storage.delete(mine)
    assert not mine.exists()


def test_linked_packs_folder_is_refused(pack, tmp_path):
    os.rename(pack.parent, tmp_path / "real")
    link(pack.parent, tmp_path / "real")
    refused(pack, "link to another folder")
    refused(tmp_path / "real" / pack.name, "link to another folder")


def test_evaluation_files_of_the_user_survive(outside):
    (outside / "eval").mkdir()
    (outside / "eval" / "report.json").write_text('{"score": 3}', encoding="utf-8")
    (outside / "eval" / "draft.json").write_text('["mine"]', encoding="utf-8")
    assert "eval" in storage.delete(outside)["kept"]
    assert {"eval/report.json", "eval/draft.json"} <= tree(outside).keys()


def test_evaluation_files_of_ragpack_are_deleted(outside):
    from ragpack import evaluate
    evaluate.eval_check(outside, [{"question": "run?", "answer": "make", "evidence": ["Makefile:4"]}])
    evaluate.eval_record(outside, [{"index": 0, "judge": "supported"}])
    storage.delete(outside)
    assert not (outside / "eval").exists()


# ---------- failures around a deletion ----------

def test_first_scan_and_damaged_manifest(pack):
    (pack / "manifest.json").write_text("{", encoding="utf-8")
    p = storage.info(pack)
    assert p["damaged"] and not p["unfinished"] and p["documents"] == {}
    good = pack.parent / "other-0123abcd"
    good.mkdir()
    (good / "manifest.json").write_text(json.dumps({"repo": {"name": "other"}, "revision": {}, "profile": "quick",
                                                    "documents": []}), encoding="utf-8")
    assert [x["repo"] for x in registry.list_packs()] == ["other"]


def test_locked_list_is_reported_after_the_deletion(pack, sample_repo, monkeypatch, capsys):
    monkeypatch.setattr(jsonio, "LOCK_TIMEOUT", 0.1)
    with jsonio.locked(registry._file()):
        code, out = run(capsys, "delete", pack, "--yes")
        assert code == 0 and out["deleted"] is True and out["entry_kept"] is True
    assert not pack.exists() and len(registry.load()) == 1
    pk.scan(sample_repo, "quick")
    with jsonio.locked(registry._file()):
        code, out = run(capsys, "repos", "--remove", sample_repo, "--delete-pack")
        assert code == 0 and out == {"removed": False, "pack_deleted": True, "entry_kept": True}
    assert not pack.exists()
    pk.scan(sample_repo, "quick")
    with jsonio.locked(registry._file()):
        assert cli.main(["delete", str(pack), "--yes"]) == 0
    assert "entry is still there" in capsys.readouterr().out


def test_read_only_file_outside(outside):
    (outside / "docs" / "ops.md").chmod(0o444)
    storage.delete(outside)
    assert not (outside / "docs" / "ops.md").exists()


def test_empty_folder_that_stays_is_not_kept(sample_repo, tmp_path, monkeypatch):
    out = tmp_path / "only"
    pk.scan(sample_repo, "quick", out)
    monkeypatch.setattr(storage.Path, "rmdir", lambda self: (_ for _ in ()).throw(PermissionError(13, "in use")))
    assert "kept" not in storage.delete(out)
    assert tree(out) == {}


def test_vanished_pack_is_not_created_again(pack, dest, monkeypatch):
    real = storage._identity
    gone = pack.with_name("moved-0123abcd")

    def vanish(folder):
        found = real(folder)
        if pack.exists() and not gone.exists():
            os.rename(pack, gone)
        return found

    monkeypatch.setattr(storage, "_identity", vanish)
    with pytest.raises(storage.DeleteError, match="removed by another program"):
        storage.delete_data(pack)
    assert not pack.exists()
    os.rename(gone, pack)
    with pytest.raises(ValueError, match="does not exist any more"):
        storage.copy(pack, dest)
    assert not pack.exists() and not list(dest.iterdir())


# ---------- path spellings and long paths ----------

@WINDOWS_ONLY
@pytest.mark.parametrize("form", ["prefix", "network", "short"])
@pytest.mark.parametrize("where", ["data", "outside"])
def test_other_spellings_of_a_path(pack, outside, sample_repo, form, where):
    target = pack if where == "data" else outside
    if where == "data":
        pk.scan(sample_repo, "quick")
    if form == "prefix":
        other = "\\\\?\\" + str(target)
    elif form == "network":
        other = "\\".join(["", "", "localhost", str(target).replace(":", "$", 1)])
    else:
        import ctypes
        buffer = ctypes.create_unicode_buffer(500)
        ctypes.windll.kernel32.GetShortPathNameW(str(target), buffer, 500)
        other = buffer.value
    if not Path(other).is_dir():
        pytest.skip("this spelling is not available here")
    assert storage.info(storage.locate(other))["listed"]
    with pytest.raises(ValueError, match="inside the pack"):
        storage.copy(target, Path(other) / "docs")
    storage.delete(other)
    assert registry.load() == [] and not (target / "manifest.json").exists()


@WINDOWS_ONLY
def test_long_paths_are_deleted(pack, outside):
    for folder in (pack, outside):
        doc_id = "modules/" + "/".join(["m" * 80] * 3)
        path = storage._long(folder / "docs" / f"{doc_id}.md")
        path.parent.mkdir(parents=True)
        path.write_text(f'---\n{{"id": "{doc_id}"}}\n---\nx\n', encoding="utf-8")
        set_ids(folder, [doc_id])
        assert len(str(folder / "docs" / doc_id)) > 260
        storage.delete(folder)
        assert not os.path.lexists(path)
    assert not pack.exists() and tree(outside).keys() == {"notes.txt", "docs/own.md"}


@WINDOWS_ONLY
def test_copy_with_too_long_paths_is_refused(pack, dest):
    deep = dest / ("d" * (238 - len(str(dest))))
    deep.mkdir()
    for docs_only in (True, False):
        with pytest.raises(ValueError, match="longer than 259 characters"):
            storage.copy(pack, deep, docs_only)
        assert not list(deep.iterdir())


@pytest.mark.parametrize("name", ["codemap.json", "chunks.jsonl"])
def test_copy_needs_the_search_data(pack, dest, name):
    (pack / name).unlink()
    with pytest.raises(ValueError, match="search data"):
        storage.copy(pack, dest)
    assert not list(dest.iterdir())
    storage.copy(pack, dest, docs_only=True)


def test_copy_is_reported_when_it_cannot_be_opened(pack, dest, monkeypatch, capsys):
    def fail(path):
        raise OSError(5, "no file manager")

    monkeypatch.setattr(storage, "open_path", fail)
    code, out = run(capsys, "copy", pack, dest, "--open")
    assert code == 0 and out["opened"] is False and Path(out["path"]).is_dir()


# ---------- command line ----------

@pytest.fixture
def opened(monkeypatch) -> list[str]:
    calls = []
    monkeypatch.setattr(storage, "open_path", lambda p: calls.append(str(p)))
    return calls


def test_cli_storage_and_open(pack, sample_repo, dest, isolated_home, opened, capsys):
    assert run(capsys, "storage")[1] == storage.overview()
    assert run(capsys, "storage", sample_repo)[1] == storage.info(pack)
    assert run(capsys, "open-folder")[1] == {"opened": str(isolated_home)}
    assert run(capsys, "open-folder", sample_repo)[1] == {"opened": str(pack)}
    code, out = run(capsys, "copy", pack, dest, "--docs-only", "--open")
    assert code == 0 and out.keys() == {"path", "files", "bytes", "not_written", "stale"}
    assert opened == [str(isolated_home), str(pack), out["path"]]
    assert run(capsys, "open-folder", sample_repo.parent)[0] == 1 and len(opened) == 3
    assert cli.main(["storage"]) == 0
    text = capsys.readouterr().out
    assert str(isolated_home) in text and "demo: 2 written" in text and str(pack) in text


def test_cli_delete_needs_a_confirmation(pack, sample_repo, monkeypatch, capsys):
    code, out = run(capsys, "delete", pack)
    assert code == 1 and "--yes" in out["error"]
    assert cli.main(["delete", str(pack)]) == 1  # no terminal
    monkeypatch.setattr(cli.sys, "stdin", type("Terminal", (), {"isatty": lambda self: True})())
    monkeypatch.setattr("builtins.input", lambda prompt: "n")
    assert cli.main(["delete", str(pack)]) == 1 and pack.is_dir()
    text = capsys.readouterr().out
    assert str(pack) in text and "KB" in text and "Nothing was deleted" in text
    monkeypatch.setattr("builtins.input", lambda prompt: "y")
    assert cli.main(["delete", str(pack)]) == 0 and not pack.exists()
    assert f"Deleted {pack}" in capsys.readouterr().out
    code, out = run(capsys, "delete", sample_repo, "--yes")
    assert code == 1 and "no pack found" in out["error"]


def test_cli_delete_json(pack, capsys):
    code, out = run(capsys, "delete", pack, "--yes")
    assert code == 0 and out.keys() == {"deleted", "bytes"} and out["deleted"] is True and not pack.exists()


def test_open_path_uses_the_file_manager(monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(storage.os, "startfile", lambda p: calls.append(["start", str(p)]), raising=False)
    monkeypatch.setattr(storage.subprocess, "run", lambda cmd, check: calls.append(cmd))
    for platform in ("win32", "darwin", "linux"):
        monkeypatch.setattr(storage.sys, "platform", platform)
        storage.open_path(tmp_path)
    assert calls == [[c, str(tmp_path)] for c in ("start", "open", "xdg-open")]


def test_no_mcp_tool_for_storage():
    from ragpack.mcp_server import server
    names = {t.name for t in asyncio.run(server.list_tools())}
    assert not [n for n in names if any(w in n for w in ("delete", "remove", "storage", "copy", "open"))]


def test_list_packs_skips_unfinished_deletions(pack, sample_repo):
    assert len(registry.list_packs()) == 1 and pack == pack_dir_for(sample_repo)
    os.rename(pack, pack.with_name(pack.name + storage.DELETING))
    assert registry.list_packs() == []
