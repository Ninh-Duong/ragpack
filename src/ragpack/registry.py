"""Scanned repositories (repos.json in the data directory) and their up-to-date status."""

import hashlib
import json
import shutil
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from ragpack.paths import data_dir


def _file() -> Path:
    return data_dir() / "repos.json"


def load() -> list[dict]:
    return json.loads(_file().read_text(encoding="utf-8")) if _file().is_file() else []


def _save(entries: list[dict]) -> None:
    _file().parent.mkdir(parents=True, exist_ok=True)
    _file().write_text(json.dumps(entries, indent=1), encoding="utf-8")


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
    entries = [e for e in load() if e["path"] != str(repo)]
    entries.append({"path": str(repo), "name": repo.name, "pack": str(pack), "profile": profile,
                    "last_scan": datetime.now(UTC).isoformat(timespec="seconds"),
                    "revision": revision, "fingerprint": fingerprint(repo)})
    _save(entries)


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
    entries = load()
    entry = next((e for e in entries if e["path"] == target), None)
    if entry is None:
        raise ValueError(f"{path} is not in the repository list")
    _save([e for e in entries if e is not entry])
    if delete_pack:
        shutil.rmtree(entry["pack"], ignore_errors=True)
    return {"removed": True, "pack_deleted": delete_pack}
