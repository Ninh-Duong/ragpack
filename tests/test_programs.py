"""A scanned repository must not be able to start a program: not by its git settings, its files or their names."""

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from ragpack import cli, impact, ingest, programs, registry, security, storage
from ragpack import pack as pk
from ragpack.paths import pack_dir_for

WINDOWS = sys.platform == "win32"


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def read_all(repo: Path) -> None:
    ingest.revision(repo)
    ingest.git(repo, "ls-files", "-co", "--exclude-standard", "-z")
    impact.changed_files(repo)
    registry.fingerprint(repo)


@pytest.fixture
def trap(sample_repo, tmp_path):
    """A changed repository, and a command that leaves a mark when git runs it."""
    git(sample_repo, "config", "core.autocrlf", "false")
    (sample_repo / ".gitattributes").write_text("*.py filter=x=y\n", encoding="utf-8")
    (sample_repo / "config.py").write_text("DEBUG = False\n", encoding="utf-8")
    mark = tmp_path / "mark"
    return sample_repo, mark, f"echo ran >> '{mark.as_posix()}'; "


@pytest.mark.parametrize("key, rest", [("core.fsmonitor", "false"), ("filter.x=y.clean", "cat"), ("filter.x=y.process", "false")])
def test_commands_in_the_settings_of_a_repository_do_not_run(trap, key, rest):
    repo, mark, command = trap
    git(repo, "config", key, command + rest)
    subprocess.run(["git", "-C", str(repo), "diff"], capture_output=True)
    assert mark.exists(), "plain git runs it, so this test would notice"
    mark.unlink()
    read_all(repo)
    assert not mark.exists()


@pytest.mark.parametrize("where", ["include", "worktree", "subfolder"])
def test_filters_named_elsewhere_do_not_run(trap, tmp_path, where):
    repo, mark, command = trap
    if where == "include":
        other = tmp_path / "other"
        git(repo, "config", "-f", str(other), "filter.x=y.clean", command + "cat")
        git(repo, "config", "include.path", other.as_posix())
    elif where == "worktree":
        git(repo, "config", "extensions.worktreeConfig", "true")
        git(repo, "config", "--worktree", "filter.x=y.clean", command + "cat")
    else:
        git(repo, "config", "filter.x=y.clean", command + "cat")
        (repo / "src/app/util.py").write_text("changed\n", encoding="utf-8")
        repo = repo / "src"
    subprocess.run(["git", "-C", str(repo), "diff"], capture_output=True)
    assert mark.exists()
    mark.unlink()
    read_all(repo)
    assert not mark.exists()


def test_hooks_of_a_repository_do_not_run(trap):
    repo, mark, command = trap
    hook = repo / ".git/hooks/post-index-change"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\n{command}\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    read_all(repo)
    assert not mark.exists()


def test_filters_of_a_submodule_do_not_run(trap, tmp_path):
    repo, mark, command = trap
    sub = tmp_path / "sub"
    shutil.copytree(repo, sub)
    git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "sub")
    inner = repo / "sub"
    (inner / ".gitattributes").write_text("*.py filter=x\n", encoding="utf-8")
    (inner / "config.py").write_text("DEBUG = None\n", encoding="utf-8")
    git(inner, "config", "filter.x.clean", command + "cat")
    subprocess.run(["git", "-C", str(inner), "diff"], capture_output=True)
    assert mark.exists()
    mark.unlink()
    read_all(repo)
    assert not mark.exists()


def test_filters_of_the_user_stay(trap, monkeypatch, tmp_path):
    repo, mark, command = trap
    own = tmp_path / "gitconfig"
    own.write_text('[filter "x=y"]\n\tclean = tr a-z A-Z\n', encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(own))
    git(repo, "config", "filter.x=y.clean", command + "cat")
    assert "+DEBUG = FALSE" in programs.git(repo, "diff").stdout.decode()
    assert not mark.exists()


def test_settings_in_the_environment_are_kept(monkeypatch):
    for name, value in (("COUNT", "1"), ("KEY_0", "a.b"), ("VALUE_0", "c")):
        monkeypatch.setenv(f"GIT_CONFIG_{name}", value)
    env = programs.git_env()
    assert env["GIT_CONFIG_COUNT"] == "3" and env["GIT_CONFIG_KEY_0"] == "a.b" and env["GIT_CONFIG_KEY_1"] == "core.fsmonitor"


def test_a_program_in_the_current_folder_is_not_used(monkeypatch, tmp_path):
    for name in ("git", "git.exe", "code", "code.cmd", "planted", "planted.exe"):
        (tmp_path / name).write_text("", encoding="utf-8")
        (tmp_path / name).chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("NoDefaultCurrentDirectoryInExePath", raising=False)
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", os.environ["PATH"]]))
    assert Path(programs.git_program()).parent != tmp_path
    assert security.tool_path("planted") is None
    monkeypatch.setenv("PATH", ".")
    assert programs.vscode() is None
    with pytest.raises(FileNotFoundError, match="Git was not found"):
        programs.git_program()


def test_vscode_is_started_without_a_shell(monkeypatch, tmp_path):
    (tmp_path / "bin").mkdir()
    shim = tmp_path / "bin" / ("code.cmd" if WINDOWS else "code")
    shim.write_text("", encoding="utf-8")
    shim.chmod(0o755)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    if WINDOWS:
        assert programs.vscode() is None  # only the batch file is there
        (tmp_path / "Code.exe").write_text("", encoding="utf-8")
        assert programs.vscode() == str(tmp_path / "Code.exe")
    else:
        assert programs.vscode() == str(shim)


def test_start_also_works_in_a_group_that_cannot_be_left(monkeypatch, tmp_path):
    real, flags = subprocess.Popen, []

    def popen(command, creationflags=0, **kw):
        flags.append(creationflags)
        if WINDOWS and creationflags & subprocess.CREATE_BREAKAWAY_FROM_JOB:
            raise PermissionError
        return real(command, creationflags=creationflags, **kw)

    monkeypatch.setattr(subprocess, "Popen", popen)
    programs.start([sys.executable, "-c", f"open({str(tmp_path / 'ran')!r}, 'w').close()"])
    end = time.monotonic() + 30  # a busy computer needs longer than start() waits
    while not (tmp_path / "ran").exists() and time.monotonic() < end:
        time.sleep(0.1)
    assert (tmp_path / "ran").exists() and len(flags) == (2 if WINDOWS else 1)


def test_open_citation(sample_repo, monkeypatch, capsys):
    name = "src/a&mark&b.py"
    (sample_repo / name).write_text("x = 1\n", encoding="utf-8")
    pk.scan(sample_repo, "quick")
    pack, calls = str(pack_dir_for(sample_repo)), []
    monkeypatch.setattr(programs, "vscode", lambda: "Code.exe")
    monkeypatch.setattr(programs, "start", calls.append)
    assert cli.main(["open-citation", pack, f"{name}:1-1"]) == 0
    assert calls == [["Code.exe", "-g", f"{sample_repo / name}:1"]]
    assert cli.main(["open-citation", pack, f"{name}:x"]) == 1 and len(calls) == 1

    monkeypatch.setattr(programs, "vscode", lambda: None)
    monkeypatch.setattr(storage, "open_path", lambda p: calls.append(p))
    assert cli.main(["open-citation", pack, f"{name}:1"]) == 0
    assert calls[1:] == [sample_repo / "src"], "the file itself could be a script, which its default program would run"
    capsys.readouterr()
