"""Feature 014: repository state by content, packs that follow a moved repository, and web links."""

import json
import os
import shutil
import subprocess
import webbrowser
from pathlib import Path

import pytest

from ragpack import cli, jsonio, registry, storage
from ragpack import pack as pk
from ragpack.paths import pack_dir_for


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   check=True, capture_output=True)


@pytest.fixture(autouse=True)
def quick_retries(monkeypatch):
    monkeypatch.setattr(storage, "RETRY_SECONDS", 0.3)


@pytest.fixture
def pack(sample_repo) -> Path:
    pack = Path(pk.scan(sample_repo, "quick")["pack"])
    assert pk.write_doc(pack, "ops", "Run", "Run it [Makefile:4-5].")["ok"]
    return pack


def state(folder: Path) -> dict:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*")
            if p.is_file() and p.suffix != ".lock"}


# ---------- state ----------

def test_a_second_edit_of_a_changed_file_is_seen(sample_repo):
    readme = sample_repo / "README.md"
    readme.write_text("one\n", encoding="utf-8")
    pk.scan(sample_repo, "quick")
    assert registry.list_repos()[0]["status"] == "up-to-date"
    readme.write_text("two\n", encoding="utf-8")  # same status text and size as before
    assert registry.list_repos()[0]["status"] == "changed"


def test_untracked_files_count_by_size_and_time(sample_repo):
    (sample_repo / "new").mkdir()
    new = sample_repo / "new" / "tệp mới.py"
    new.write_text("a = 1\n", encoding="utf-8")
    first = registry.fingerprint(sample_repo)
    assert first == registry.fingerprint(sample_repo)
    os.utime(new, ns=(1, 1))
    second = registry.fingerprint(sample_repo)
    new.write_text("a = 10\n", encoding="utf-8")
    os.utime(new, ns=(1, 1))
    assert len({first, second, registry.fingerprint(sample_repo)}) == 3
    (sample_repo / "build" / "out.txt").write_text("ignored too\n", encoding="utf-8")
    assert registry.fingerprint(sample_repo) == registry.fingerprint(sample_repo)


def test_binary_and_staged_changes_are_seen(sample_repo):
    data = sample_repo / "data.bin"
    data.write_bytes(b"\0one")
    git(sample_repo, "add", "-A")
    first = registry.fingerprint(sample_repo)
    data.write_bytes(b"\0two")
    second = registry.fingerprint(sample_repo)
    git(sample_repo, "commit", "-qam", "x")
    assert len({first, second, registry.fingerprint(sample_repo)}) == 3


def test_a_repository_without_commits_and_no_repository(tmp_path):
    repo = tmp_path / "fresh"
    repo.mkdir()
    assert registry.fingerprint(repo) is None
    git(repo, "init", "-q")
    (repo / "a.py").write_text("a = 1\n", encoding="utf-8")
    git(repo, "add", "-A")
    first = registry.fingerprint(repo)
    (repo / "a.py").write_text("a = 2\n", encoding="utf-8")
    assert first and first != registry.fingerprint(repo)


def test_a_pack_inside_the_repository_does_not_change_it(sample_repo):
    pk.scan(sample_repo, "quick", sample_repo / "my pack")
    assert registry.list_repos()[0]["status"] == "up-to-date"
    (sample_repo / "README.md").write_text("x\n", encoding="utf-8")
    assert registry.list_repos()[0]["status"] == "changed"


# ---------- move ----------

def test_move_keeps_the_written_documents(sample_repo, pack, tmp_path, capsys):
    new = tmp_path / "other" / "renamed"
    new.parent.mkdir()
    before = state(pack)
    sample_repo.rename(new)
    assert registry.list_repos()[0]["status"] == "missing"
    assert cli.main(["repos", "--move", str(sample_repo), str(new), "--json"]) == 0
    moved = Path(json.loads(capsys.readouterr().out)["pack"])
    assert moved == pack_dir_for(new) and not pack.exists()
    changed = {k for k, v in state(moved).items() if before[k] != v}
    assert changed == {"repo_path.json", "manifest.json"} and state(moved).keys() == before.keys()
    [entry] = registry.list_repos()
    assert (entry["path"], entry["name"], entry["pack"], entry["status"]) == (str(new), "renamed", str(moved), "up-to-date")
    assert pk.load_manifest(moved)["repo"]["name"] == "renamed" and pk.repo_root(moved) == new
    assert "Makefile" not in pk.read_file(moved, "README.md")
    status = {d["doc_id"] for d in pk.scan(new, "quick")["pending"]}
    assert "ops" not in status and "overview" in status  # a rescan finds the documents again


def refused(old: Path, new: Path, pack: Path, match: str) -> None:
    before, entries = state(pack), registry.load()
    with pytest.raises(ValueError, match=match):
        storage.move(old, new)
    assert state(pack) == before and registry.load() == entries


def test_move_refuses_a_folder_that_is_not_the_repository(sample_repo, pack, tmp_path):
    new = tmp_path / "moved"
    shutil.copytree(sample_repo, new)
    refused(sample_repo, tmp_path / "nothing", pack, "not a folder")
    plain = tmp_path / "plain"
    plain.mkdir()
    refused(sample_repo, plain, pack, "not a git repository")
    git(plain, "init", "-q")
    (plain / "README.md").write_text("other\n", encoding="utf-8")
    git(plain, "add", "-A")
    refused(sample_repo, plain, pack, "another repository")  # no commit yet
    git(plain, "commit", "-qm", "x")
    refused(sample_repo, plain, pack, "another repository")
    refused(sample_repo, new / "src", pack, "not the folder that was scanned")
    refused(tmp_path / "unknown", new, pack, "not in the repository list")
    refused(sample_repo, sample_repo, pack, "already in the repository list")


def test_move_overwrites_no_other_pack(sample_repo, pack, tmp_path):
    new = tmp_path / "moved"
    shutil.copytree(sample_repo, new)
    other = Path(pk.scan(new, "quick")["pack"])
    kept = state(other)
    refused(sample_repo, new, pack, "already in the repository list")
    registry.remove(str(new))
    refused(sample_repo, new, pack, "already has a pack")
    assert state(other) == kept


def test_move_refuses_a_pack_without_commit(tmp_path):
    repo = tmp_path / "fresh"
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "a.py").write_text("a = 1\n", encoding="utf-8")
    pack = Path(pk.scan(repo, "quick")["pack"])
    new = tmp_path / "moved"
    shutil.copytree(repo, new)
    refused(repo, new, pack, "without a commit")


def test_move_waits_for_no_run_and_undoes_a_failure(sample_repo, pack, tmp_path, monkeypatch):
    new = tmp_path / "moved"
    shutil.copytree(sample_repo, new)
    with pk.run_lock(pack):
        refused(sample_repo, new, pack, pk.BUSY)
    monkeypatch.setattr(jsonio, "LOCK_TIMEOUT", 0.2)
    with jsonio.locked(registry._file()):  # the list, written last, cannot be changed
        refused(sample_repo, new, pack, "was not moved")
    assert not pack_dir_for(new).exists()
    assert storage.move(sample_repo, new)["moved"]


@pytest.mark.skipif(os.name != "nt", reason="an open file blocks a move only on Windows")
def test_move_with_an_open_file_changes_nothing(sample_repo, pack, tmp_path):
    new = tmp_path / "moved"
    shutil.copytree(sample_repo, new)
    with open(pack / "codemap.json", encoding="utf-8"):
        refused(sample_repo, new, pack, "was not moved")


def test_a_pack_in_a_folder_of_the_user_stays_there(sample_repo, tmp_path):
    out, new = tmp_path / "mine", tmp_path / "moved"
    pk.scan(sample_repo, "quick", out)
    sample_repo.rename(new)
    assert storage.move(sample_repo, new)["pack"] == str(out)
    assert pk.repo_root(out) == new and registry.list_repos()[0]["status"] == "up-to-date"


def test_a_pack_inside_the_repository_moves_with_it(sample_repo, tmp_path):
    new = tmp_path / "moved"
    pk.scan(sample_repo, "quick", sample_repo / "kb")
    sample_repo.rename(new)
    assert storage.move(sample_repo, new)["pack"] == str(new / "kb")
    assert registry.list_repos()[0]["status"] == "up-to-date"


# ---------- links ----------

def test_open_link_passes_only_web_addresses(monkeypatch, capsys):
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url: opened.append(url) or True)
    for url in ("https://example.com/a?b=1#c", "HTTP://127.0.0.1:8000/"):
        assert cli.main(["open-link", url, "--json"]) == 0
    assert opened == ["https://example.com/a?b=1#c", "HTTP://127.0.0.1:8000/"]
    for url in ("javascript:alert(1)", "file:///etc/passwd", "https://", "https:example.com", "//example.com", "calc.exe",
                "http://a b.com", "http://a.com/\nx", "http://a.com\\@b.com", "http://[x"):
        assert cli.main(["open-link", url, "--json"]) == 1, url
    assert len(opened) == 2
    monkeypatch.setattr(webbrowser, "open", lambda url: False)
    capsys.readouterr()
    assert cli.main(["open-link", "https://example.com", "--json"]) == 1
    assert "no browser" in json.loads(capsys.readouterr().out)["error"]
