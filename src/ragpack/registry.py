"""Scanned repositories (repos.json in the data directory) and their up-to-date status."""

import hashlib
import os
import re
import subprocess
from collections import Counter
from pathlib import Path

from ragpack import jsonio
from ragpack.pack import now
from ragpack.paths import data_dir


def _file() -> Path:
    return data_dir() / "repos.json"


def load() -> list[dict]:
    return jsonio.read_json(_file(), [])


def _update(change) -> list[dict]:
    """Locked read-modify-write of repos.json, so concurrent scans keep every entry."""
    return jsonio.update_json(_file(), change, default=[], indent=1)


def plain_path(path: str | Path) -> Path:
    """Absolute path without the \\\\?\\ prefix of Windows."""
    text = os.path.abspath(path)
    if m := re.match(r"\\\\[?.]\\(?:(UNC\\)|(?=[A-Za-z]:\\))", text, re.I):
        text = ("\\\\" if m[1] else "") + text[m.end():]
    return Path(text)


def same_file(a: str | Path, b: str | Path) -> bool:
    try:
        x, y = os.stat(a), os.stat(b)
    except OSError:
        return False
    return x.st_ino != 0 and (x.st_dev, x.st_ino) == (y.st_dev, y.st_ino)  # some network drives give no number


def same_path(a: str | Path, b: str | Path) -> bool:
    """The same place under any spelling (prefix, short name, network name of this computer), also when it is gone."""
    a, b = plain_path(a), plain_path(b)
    if os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b)) or same_file(a, b):
        return True
    return (os.path.normcase(a.name) == os.path.normcase(b.name) and not a.exists() and not b.exists()
            and same_file(a.parent, b.parent))


def fingerprint(repo: Path) -> str | None:
    """Hash of HEAD plus working-tree status; changes on any commit or file edit."""
    out = []
    for args in (["rev-parse", "HEAD"], ["status", "--porcelain"]):
        r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
        if r.returncode and args[0] == "status":
            return None
        out.append(r.stdout)
    return hashlib.sha256("".join(out).encode()).hexdigest()[:16]


def record(repo: Path, pack: Path, profile: str, revision: str | None) -> None:
    repo = repo.resolve()
    entry = {"path": str(repo), "name": repo.name, "pack": os.path.abspath(pack), "profile": profile,
             "last_scan": now(), "revision": revision, "fingerprint": fingerprint(repo)}
    _update(lambda entries: [e for e in entries if e["path"] != str(repo)] + [entry])


def status(entry: dict) -> str:
    repo = Path(entry["path"])
    if not repo.is_dir():
        return "missing"
    return "up-to-date" if fingerprint(repo) == entry.get("fingerprint") else "changed"


def list_repos() -> list[dict]:
    return [{**e, "status": status(e)} for e in load()]


def list_packs() -> list[dict]:
    """Packs in the data directory with revision, profile and document status counts; damaged ones are left out."""
    out = []
    for m in sorted((data_dir() / "packs").glob("*/manifest.json")):
        if m.parent.name.endswith(".deleting"):  # left by an interrupted deletion
            continue
        try:
            man = jsonio.read_json(m)
            out.append({"pack": str(m.parent), "repo": man["repo"]["name"], "revision": man["revision"],
                        "profile": man["profile"], "documents": dict(Counter(d["status"] for d in man["documents"]))})
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return out


def entries_of(pack: str | Path) -> list[str]:
    """The pack paths, as written in the list, that mean this folder."""
    return [e["pack"] for e in load() if same_path(e["pack"], pack)]


def forget(packs: list[str], path: str | None = None) -> bool:
    """Drop the entries of deleted packs, and of `path`; False when the list cannot be changed now."""
    if not packs and path is None:
        return True
    try:
        _update(lambda entries: [e for e in entries if e["pack"] not in packs and e["path"] != path])
        return True
    except OSError:  # locked or read-only
        return False


def remove(path: str, delete_pack: bool = False) -> dict:
    """Take a repository off the list. With delete_pack its data goes first; when that fails the entry stays."""
    target = str(Path(path).resolve())
    entry = next((e for e in load() if e["path"] == target), None)
    if entry is None:
        raise ValueError(f"{path} is not in the repository list")
    if delete_pack:
        from ragpack import storage
        if data := storage.existing(entry["pack"]):
            packs = entries_of(entry["pack"])  # also another repository scanned into the same folder
            storage.delete_data(data)
            if forget(packs, target):
                return {"removed": True, "pack_deleted": True}
            return {"removed": False, "pack_deleted": True, "entry_kept": True}
    _update(lambda entries: [e for e in entries if e["path"] != target])
    return {"removed": True, "pack_deleted": False}
