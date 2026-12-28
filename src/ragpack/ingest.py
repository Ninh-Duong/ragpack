"""List the files to scan: git-tracked, not ignored, not secret, not binary, within limits."""

import fnmatch
import hashlib
import os
import subprocess
from pathlib import Path

from ragpack.progress import Progress

SECRET_FILES = [".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12", "id_rsa*", "id_ed25519*",
                "*.jks", "*.keystore", "credentials.json", ".npmrc", ".pypirc", ".git-credentials", ".netrc",
                ".dockercfg", "*.tfvars", "*.tfstate", "*.tfstate.*", "kubeconfig"]
MAX_FILE_BYTES = 1024**2


UTF16_MARKS = (b"\xff\xfe", b"\xfe\xff")


def decode(data: bytes) -> str:
    """Text of a file with "\\n" line ends. UTF-16 is read when the file says so, as SQL Server tools write it."""
    encoding = "utf-16" if data[:2] in UTF16_MARKS else "utf-8"
    return data.decode(encoding, errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if r.returncode:
        raise ValueError(f"{repo} is not a git repository: {r.stderr.strip()}")
    return r.stdout


def revision(repo: Path) -> dict:
    commit = git(repo, "rev-parse", "HEAD").strip() if _has_commits(repo) else None
    return {"commit": commit, "dirty": bool(git(repo, "status", "--porcelain").strip())}


def _has_commits(repo: Path) -> bool:
    return subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "HEAD"],
                          capture_output=True).returncode == 0


def is_secret_file(path: str) -> bool:
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatch(name, pat) for pat in SECRET_FILES)


def _outside(names: list[str], repo: Path, pack: Path | None) -> tuple[list[str], list[dict]]:
    """Leave out the pack when it lies in the repository: it is output, and its lock file cannot be read now."""
    try:
        inside = pack.resolve().relative_to(repo.resolve()).as_posix() if pack else None
    except ValueError:
        inside = None
    if inside is None:
        return names, []
    if inside == ".":  # the repository root is the pack: only the lock file is known to be ours
        return [n for n in names if n != "write-run.lock"], []
    prefix = os.path.normcase(inside + "/")
    kept = [n for n in names if not os.path.normcase(n).startswith(prefix)]
    return kept, [{"path": inside, "reason": "pack folder"}] if len(kept) < len(names) else []


def list_files(repo: Path, profile: dict, on_read=None, pack: Path | None = None,
               progress: Progress | None = None) -> tuple[list[str], list[dict]]:
    """Return (files, skipped) with repository-relative forward-slash paths.

    Each kept file is read once; `on_read(path, data)` receives its bytes so callers need no second read.
    Name, size and profile limits are checked before the read, so files past a limit are never opened.
    `pack` is where this scan writes; nothing below it is read.
    """
    names = [n for n in git(repo, "ls-files", "-co", "--exclude-standard", "-z").split("\0") if n]
    names, skipped = _outside(names, repo, pack)
    files, total, progress = [], 0, progress or Progress()
    for done, name in enumerate(sorted(names)):
        progress.scan("files", "reading", done, len(names))
        full = repo / name
        if not full.is_file():
            continue
        size = full.stat().st_size
        reason = _skip_reason(name, size, len(files), total, profile)
        data = None if reason else full.read_bytes()
        if data is not None and b"\0" in data[:8192] and data[:2] not in UTF16_MARKS:
            reason = "binary"
        if reason:
            skipped.append({"path": name, "reason": reason})
            continue
        files.append(name)
        total += size
        if on_read:
            on_read(name, data)
    progress.scan("files", "ok", len(names), len(names))
    return files, skipped


def _skip_reason(name: str, size: int, kept: int, total: int, profile: dict) -> str | None:
    if is_secret_file(name):
        return "secret file"
    if size > MAX_FILE_BYTES:
        return "larger than 1 MB"
    if kept >= profile["max_files"]:
        return "profile file limit"
    if total + size > profile["max_bytes"]:
        return "profile size limit"
    return None


def ignored_dirs(repo: Path) -> list[str]:
    """Git-ignored directories (untracked, collapsed by git), repository-relative without the trailing slash."""
    out = git(repo, "ls-files", "-o", "-i", "--exclude-standard", "--directory", "-z")
    return sorted(n.rstrip("/") for n in out.split("\0") if n.endswith("/"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
