"""Scanned repositories (repos.json in the data directory) and their up-to-date status."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

from ragpack import jsonio
from ragpack.pack import now
from ragpack.paths import data_dir


def _file() -> Path:
    return data_dir() / "repos.json"


def load() -> list[dict]:
    return jsonio.read_json(_file(), [])


def _save(entries: list[dict]) -> None:
    jsonio.write_json(_file(), entries, indent=1)


def _update(change) -> list[dict]:
    """Locked read-modify-write of repos.json, so concurrent scans keep every entry."""
    return jsonio.update_json(_file(), change, default=[], indent=1)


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
    entry = {"path": str(repo), "name": repo.name, "pack": str(pack), "profile": profile,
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
    """Packs in the data directory with revision, profile and document status counts."""
    out = []
    for m in sorted((data_dir() / "packs").glob("*/manifest.json")):
        man = json.loads(m.read_text(encoding="utf-8"))
        status: dict[str, int] = {}
        for d in man["documents"]:
            status[d["status"]] = status.get(d["status"], 0) + 1
        out.append({"pack": str(m.parent), "repo": man["repo"]["name"], "revision": man["revision"],
                    "profile": man["profile"], "documents": status})
    return out


def remove(path: str, delete_pack: bool = False) -> dict:
    target = str(Path(path).resolve())
    found: list[dict] = []

    def drop(entries: list[dict]) -> list[dict]:
        found.extend(e for e in entries if e["path"] == target)
        if not found:
            raise ValueError(f"{path} is not in the repository list")  # nothing is written
        return [e for e in entries if e["path"] != target]

    _update(drop)
    entry = found[0]
    if delete_pack:
        shutil.rmtree(entry["pack"], ignore_errors=True)
    return {"removed": True, "pack_deleted": delete_pack}
