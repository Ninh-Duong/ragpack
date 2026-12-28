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


def _git(repo: Path, *args: str) -> bytes | None:
    """Output of a read-only git command, which takes no lock in the repository; None when it fails."""
    r = subprocess.run(["git", "--no-optional-locks", "-C", str(repo), *args], stdin=subprocess.DEVNULL, capture_output=True)
    return None if r.returncode else r.stdout


def _pathspec(repo: Path, pack: str | Path | None) -> list[str]:
    """The scanned folder without a pack in it: ragpack writes to the pack after the fingerprint is taken."""
    try:
        inside = plain_path(pack).resolve().relative_to(repo.resolve()).as_posix() if pack else "."
    except ValueError:
        inside = "."
    # ponytail: a pack that is the repository root itself always shows "changed"; list its files if anyone does that
    return ["--", ".", *([f":(exclude,literal){inside}"] if inside != "." else [])]


def fingerprint(repo: Path, pack: str | Path | None = None) -> str | None:
    """Hash of HEAD, the content of tracked changes, and name, size and modification time of untracked files."""
    where = _pathspec(repo, pack)
    others = _git(repo, "ls-files", "-o", "--exclude-standard", "-z", *where)
    if others is None:
        return None
    head = _git(repo, "rev-parse", "--verify", "HEAD")
    base = (head or _git(repo, "hash-object", "-t", "tree", "--stdin") or b"").decode().strip()  # no commit: empty tree
    diff = _git(repo, "diff", "--no-ext-diff", "--no-textconv", "--full-index", base, *where)
    digest = hashlib.sha256(b"\0".join((base.encode(), diff or b"", others)))
    for name in filter(None, others.split(b"\0")):
        try:
            st = os.lstat(repo / os.fsdecode(name))
            digest.update(f"{st.st_size}:{st.st_mtime_ns};".encode())
        except OSError:
            digest.update(b"-;")
    return digest.hexdigest()[:16]


def record(repo: Path, pack: Path, profile: str, revision: str | None) -> None:
    repo = repo.resolve()
    entry = {"path": str(repo), "name": repo.name, "pack": os.path.abspath(pack), "profile": profile,
             "last_scan": now(), "revision": revision, "fingerprint": fingerprint(repo, pack)}
    _update(lambda entries: [e for e in entries if e["path"] != str(repo)] + [entry])


def status(entry: dict) -> str:
    repo = Path(entry["path"])
    if not repo.is_dir():
        return "missing"
    return "up-to-date" if fingerprint(repo, entry.get("pack")) == entry.get("fingerprint") else "changed"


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


def relocate(old: str, new: Path, pack: Path) -> None:
    """Point the entry of `old` to its new folder and pack; ValueError when the list changed meanwhile."""
    def change(entries: list[dict]) -> list[dict]:
        if any(same_path(e["path"], new) for e in entries) or not any(e["path"] == old for e in entries):
            raise ValueError("the repository list was changed by another program meanwhile")
        moved = {"path": str(new), "name": new.name, "pack": str(pack)}
        return [{**e, **moved} if e["path"] == old else e for e in entries]
    _update(change)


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
