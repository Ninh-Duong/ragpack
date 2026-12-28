"""Data, asset and pack locations."""

import hashlib
import os
import re
import sys
from pathlib import Path

LEFTOVER = re.compile(r"(?P<pack>.+?)(?:\.\d+)?\.deleting")  # a pack whose deletion did not finish


def data_dir() -> Path:
    if home := os.environ.get("RAGPACK_HOME"):
        return Path(home)
    if local := os.environ.get("LOCALAPPDATA"):
        # Not %LOCALAPPDATA%\ragpack: the per-user installer puts the program there, and an
        # uninstall must never touch packs or settings.
        return Path(local) / "ragpack-data"
    return Path.home() / ".local" / "share" / "ragpack"


def assets_dir() -> Path:
    if assets := os.environ.get("RAGPACK_ASSETS"):
        return Path(assets)
    if getattr(sys, "frozen", False):
        # Installed: <install>/ragpack/ragpack.exe next to <install>/assets. MCP clients start the
        # executable directly, without RAGPACK_ASSETS, so this must work on its own.
        return Path(sys.executable).resolve().parent.parent / "assets"
    return Path(__file__).resolve().parents[2] / "assets"


def path_hash(repo: Path) -> str:
    return hashlib.sha256(str(repo.resolve()).lower().encode()).hexdigest()[:8]


def pack_dir_for(repo: Path) -> Path:
    repo = repo.resolve()
    return data_dir() / "packs" / f"{repo.name}-{path_hash(repo)}"


def beside_pack(kind: str, pack: Path) -> Path:
    """The folder of chats or people data of a pack. Packs elsewhere can share a name, so theirs holds the path too."""
    pack = Path(pack).resolve()
    if pack.parent != (data_dir() / "packs").resolve():
        return data_dir() / kind / f"{pack.name}-{path_hash(pack)}"
    left = LEFTOVER.fullmatch(pack.name)
    return data_dir() / kind / (left["pack"] if left else pack.name)


def resolve_pack(arg: str | Path) -> Path:
    """Accept a pack folder or a repository path; return the pack folder."""
    p = Path(arg)
    if (p / "manifest.json").is_file():
        return p
    pack = pack_dir_for(p)
    if (pack / "manifest.json").is_file():
        return pack
    raise FileNotFoundError(f"no pack found for {arg}; run 'ragpack scan' first")
