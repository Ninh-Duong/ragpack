"""List the files to scan: git-tracked, not ignored, not secret, not binary, within limits."""

import fnmatch
import hashlib
import subprocess
from pathlib import Path

SECRET_FILES = [".env", ".env.*", "*.pem", "*.key", "*.pfx", "*.p12", "id_rsa*", "id_ed25519*",
                "*.jks", "*.keystore", "credentials.json", ".npmrc", ".pypirc", ".git-credentials", ".netrc",
                ".dockercfg", "*.tfvars", "*.tfstate", "*.tfstate.*", "kubeconfig"]
MAX_FILE_BYTES = 1024**2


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


def _skip_reason(full: Path) -> str | None:
    size = full.stat().st_size
    if size > MAX_FILE_BYTES:
        return "larger than 1 MB"
    with full.open("rb") as f:
        if b"\0" in f.read(8192):
            return "binary"
    return None


def list_files(repo: Path, profile: dict) -> tuple[list[str], list[dict]]:
    """Return (files, skipped) with repository-relative forward-slash paths."""
    names = [n for n in git(repo, "ls-files", "-co", "--exclude-standard", "-z").split("\0") if n]
    files, skipped, total = [], [], 0
    for name in sorted(names):
        full = repo / name
        if not full.is_file():
            continue
        reason = "secret file" if is_secret_file(name) else _skip_reason(full)
        if not reason and len(files) >= profile["max_files"]:
            reason = "profile file limit"
        if not reason and total + full.stat().st_size > profile["max_bytes"]:
            reason = "profile size limit"
        if reason:
            skipped.append({"path": name, "reason": reason})
            continue
        files.append(name)
        total += full.stat().st_size
    return files, skipped


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()
