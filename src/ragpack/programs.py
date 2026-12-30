"""Finding and starting other programs without giving the scanned repository a say.

A repository can come from anybody, also with its own `.git` folder. Two things must not happen: that Windows takes a
program from the current folder, which can be the repository, and that git runs a command named in its settings.
"""

import contextlib
import os
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

WINDOWS = sys.platform == "win32"
READS_FILES = {"status", "diff"}  # they compare the files on disk, and so run the filters of the repository


def find(names: Iterable[str], folders: Iterable[Path] = ()) -> list[str]:
    """Start of the command line of a program: from the PATH, then from these folders; empty when it is not there.

    Not shutil.which: on Windows that looks in the current folder first, which can be the scanned repository."""
    on_path = [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(p)]
    places = [*on_path, *folders]
    for name in names:
        for folder in places:
            if (folder / name).is_file() and os.access(folder / name, os.X_OK):
                return [str(folder / name)]
    return []


def git_program() -> str:
    found = find(("git.exe",) if WINDOWS else ("git",))
    if not found:
        raise FileNotFoundError("Git was not found. Install it from https://git-scm.com, then try again.")
    return found[0]


def git_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """The environment for git, and for scanners that call it: no file monitor, no hooks, nothing is fetched.

    Settings go through the environment and not through `-c`, because a name in them may hold a "="."""
    values = {"core.fsmonitor": "false", "core.hooksPath": os.devnull, **(extra or {})}
    env = {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_OPTIONAL_LOCKS": "0"}
    start = int(env["GIT_CONFIG_COUNT"]) if env.get("GIT_CONFIG_COUNT", "").isdigit() else 0
    for i, (key, value) in enumerate(values.items(), start):
        env |= {f"GIT_CONFIG_KEY_{i}": key, f"GIT_CONFIG_VALUE_{i}": value}
    return env | {"GIT_CONFIG_COUNT": str(start + len(values))}


def _names_no_filter(repo: Path) -> bool:
    """Whether the settings of a usual repository show, without starting git, that it sets no filter."""
    folder = repo / ".git"
    if "GIT_DIR" in os.environ or not (folder / "config").is_file() or (folder / "commondir").exists():
        return False  # a subfolder, a worktree or a submodule: git has to find the settings
    files = [f for f in (folder / "config", folder / "config.worktree") if f.is_file()]
    text = b"".join(f.read_bytes() for f in files).lower()
    return b"filter" not in text and b"include" not in text


def _filters_off(repo: Path) -> dict[str, str]:
    """Settings that replace the filters named in the repository by those of the user, for example Git LFS, or by none."""
    if _names_no_filter(repo):
        return {}
    r = subprocess.run([git_program(), "-C", str(repo), "config", "--includes", "--show-scope", "-z",
                        "--get-regexp", r"^filter\."], stdin=subprocess.DEVNULL, capture_output=True, env=git_env())
    if r.returncode:  # 1: there are none
        return {}
    fields = r.stdout.decode("utf-8", "replace").split("\0")
    theirs, own = set(), {}
    for scope, entry in zip(fields[::2], fields[1::2], strict=False):
        key, _, value = entry.partition("\n")
        if scope in ("local", "worktree"):
            theirs.add(key)
        else:
            own[key] = value
    # Only what the repository sets: git skips `clean` as soon as `process` is set, also when that is empty.
    return {key: own.get(key, "false" if key.endswith(".required") else "") for key in sorted(theirs)}


def git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    """Run a git command that only reads; the output is bytes. Changes inside a submodule are not looked at."""
    env, command = git_env(), list(args)
    if args[0] in READS_FILES:
        env = git_env(_filters_off(repo))
        command.insert(1, "--ignore-submodules=dirty")  # git would use the settings of the submodule
    return subprocess.run([git_program(), "-C", str(repo), *command], stdin=subprocess.DEVNULL, capture_output=True, env=env)


def vscode() -> str | None:
    """VS Code, to open a file at a line. On Windows never `code.cmd`: a "&" in a file name would start a command."""
    found = find(("code.cmd",) if WINDOWS else ("code",))
    if not found:
        return None
    program = Path(found[0]).parent.parent / "Code.exe" if WINDOWS else Path(found[0])
    return str(program) if program.is_file() else None


def start(command: list[str]) -> None:
    """Start a program with a window that stays open when ragpack ends."""
    quiet = dict.fromkeys(("stdin", "stdout", "stderr"), subprocess.DEVNULL)
    if WINDOWS:
        # The launcher that pip and uv install ends everything it started, so the program has to leave its group.
        try:
            flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_BREAKAWAY_FROM_JOB
            proc = subprocess.Popen(command, creationflags=flags, **quiet)
        except PermissionError:  # this group cannot be left
            proc = subprocess.Popen(command, creationflags=subprocess.DETACHED_PROCESS, **quiet)
    else:
        proc = subprocess.Popen(command, start_new_session=True, **quiet)
    with contextlib.suppress(subprocess.TimeoutExpired):  # an open VS Code takes over the file, then this one ends
        proc.wait(5)
