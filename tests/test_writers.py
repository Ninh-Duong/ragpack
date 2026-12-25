"""Writers: states and the Claude Code process, tested with a fake program (never the real one)."""

import json
import os
import subprocess
import sys
import textwrap
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from ragpack import settings, writers

ACCOUNT = "person@example.invalid"

FAKE = '''
import json, os, subprocess, sys, time

mode, log = os.environ["FAKE_MODE"], os.environ["FAKE_LOG"]
args = sys.argv[1:]
beat = "import sys,time\\nfor _ in range(600):\\n open(sys.argv[1],'a').write('x'); time.sleep(0.05)"

def say(**event):
    sys.stdout.buffer.write(json.dumps(event, ensure_ascii=False).encode() + b"\\n")
    sys.stdout.buffer.flush()

def result(text, **more):
    say(**{"type": "result", "subtype": "success", "is_error": False, "result": text, **more})

if args == ["--version"]:
    print("1.0.7 (Claude Code)"); sys.exit()
if args == ["auth", "status"]:
    if mode == "auth-hang":
        time.sleep(60)
    if mode == "auth-old":
        print("unknown command"); sys.exit(1)
    print(json.dumps({"loggedIn": mode != "signed-out", "email": "person@example.invalid"}))
    sys.exit(mode == "signed-out")
if mode == "early-exit":
    sys.exit(3)
if mode == "old":
    print("error: unknown option '--effort'", file=sys.stderr); sys.exit(1)
if mode in ("hang", "chatty"):
    subprocess.Popen([sys.executable, "-c", beat, log])
    while mode == "chatty":
        say(type="stream_event"); time.sleep(0.05)
    time.sleep(60)

prompt = sys.stdin.buffer.read().decode("utf-8")
json.dump({"args": args, "prompt": prompt, "cwd": os.getcwd(), "files": os.listdir(),
           "env": [k for k in os.environ if k.startswith("CLAUDE")]},
          open(log, "w"))
sys.stderr.write("noise\\n" * 40000)
print("not json"); print("[1]", flush=True)
say(type="system", subtype="init", model="main-model")
say(type="rate_limit_event", rate_limit_info={"status": "allowed"})
if mode == "signed-out":
    say(type="assistant", message={"model": "<synthetic>"})
    result("Not logged in \\u00b7 Please run /login", is_error=True); sys.exit(1)
if mode == "notice":
    say(type="assistant", message={"model": "<synthetic>"}); result("You've hit your limit"); sys.exit()
if mode == "error":
    result(os.environ["FAKE_TEXT"], is_error=True, api_error_status=json.loads(os.environ["FAKE_STATUS"])); sys.exit(1)
say(type="assistant", message={"model": "main-model"})
result({"empty": " \\n"}.get(mode, "echo " + prompt), stop_reason="max_tokens" if mode == "cut" else "end_turn",
       modelUsage={"helper": {"outputTokens": 1}, "main-model": {"outputTokens": 9}})
if mode == "lingers":
    time.sleep(60)
'''


@pytest.fixture
def fake(tmp_path: Path, monkeypatch):
    """Use the fake program in the given mode; returns the file it writes to."""
    script, log = tmp_path / "fake.py", tmp_path / "log"
    script.write_text(FAKE, encoding="utf-8")
    monkeypatch.setattr(writers, "_command", lambda: [sys.executable, str(script)])
    monkeypatch.setenv("FAKE_LOG", str(log))

    def use(mode: str, text: str = "", status: int | None = None) -> Path:
        monkeypatch.setenv("FAKE_MODE", mode)
        monkeypatch.setenv("FAKE_TEXT", text)
        monkeypatch.setenv("FAKE_STATUS", json.dumps(status))
        return log
    return use


def _wait_for(path: Path) -> None:
    end = time.monotonic() + 15
    while not (path.is_file() and path.stat().st_size):
        assert time.monotonic() < end, "the fake child did not start"
        time.sleep(0.05)


def _assert_quiet(log: Path) -> None:
    """The child of the fake program writes all the time, so a file that stops growing means it ended."""
    end = time.monotonic() + 5  # SC-003
    while time.monotonic() < end:
        size = log.stat().st_size
        time.sleep(0.5)
        if log.stat().st_size == size:
            return
    pytest.fail("a child process is still running")


# --- claude_code ---

def test_success_returns_text_and_model(fake):
    log = fake("ok")
    prompt = "héllo ✓ " + "x" * 300_000  # larger than any pipe buffer
    assert writers.claude_code(prompt) == ("echo " + prompt, "main-model")
    assert json.loads(log.read_text())["prompt"] == prompt


def test_agent_gets_no_tools_servers_or_settings(fake):
    log = fake("ok")
    writers.claude_code("secret-free prompt")
    seen = json.loads(log.read_text())
    args = seen["args"]
    assert args[args.index("--tools") + 1] == ""
    assert args[args.index("--setting-sources") + 1] == ""
    assert {"-p", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"} <= set(args)
    assert not {"--mcp-config", "--allowedTools", "--dangerously-skip-permissions", "--add-dir"} & set(args)
    assert "secret-free prompt" not in args
    assert seen["files"] == [] and not Path(seen["cwd"]).exists()


def test_session_markers_are_removed_but_user_settings_stay(fake, monkeypatch):
    for name in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_MESSAGING_TOKEN"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "kept")
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "0")
    log = fake("ok")
    writers.claude_code("p")
    names = set(json.loads(log.read_text())["env"])
    assert {"CLAUDE_CONFIG_DIR", "CLAUDE_CODE_USE_BEDROCK"} <= names
    assert not names & {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_MESSAGING_TOKEN"}


def test_parallel_calls_do_not_mix(fake, monkeypatch):
    fake("ok")
    monkeypatch.setenv("FAKE_LOG", os.devnull)
    with ThreadPoolExecutor(3) as pool:
        answers = [text for text, _ in pool.map(writers.claude_code, ["a", "b", "c"])]
    assert answers == ["echo a", "echo b", "echo c"]


@pytest.mark.parametrize("mode, text, status, message", [
    ("signed-out", "", None, "not signed in"),
    ("error", "Claude AI usage limit reached|1798201800", None, "usage limit"),
    ("error", "5-hour limit reached - resets 3pm", None, "usage limit"),
    ("error", "You've hit your limit - resets 7pm", None, "usage limit"),
    ("error", "something new", 429, "usage limit"),
    ("notice", "", None, "usage limit"),
    ("old", "", None, "version 1.0.7 is not supported"),
])
def test_problems_that_stop_the_run(fake, mode, text, status, message):
    fake(mode, text, status)
    with pytest.raises(writers.WriterStopped, match=message):
        writers.claude_code("p")


@pytest.mark.parametrize("mode, text, status, message", [
    ("empty", "", None, "empty answer"),
    ("cut", "", None, "complete answer"),
    ("early-exit", "", None, "stopped before"),
    ("error", "Prompt is too long", 400, "too large"),
    ("error", "Context limit reached", None, "too large"),
    ("error", "response exceeded the 32000 output token maximum", None, "reported an error"),
    ("error", "Overloaded", 529, r"HTTP 529"),
])
def test_problems_that_fail_one_document(fake, mode, text, status, message):
    fake(mode, text, status)
    with pytest.raises(writers.WriterFailed, match=message):
        writers.claude_code("p" * 200_000)


def test_error_messages_do_not_repeat_the_agent(fake):
    fake("error", f"{ACCOUNT} cannot process PROMPT-TEXT", 500)
    with pytest.raises(writers.WriterFailed) as e:
        writers.claude_code("PROMPT-TEXT")
    assert ACCOUNT not in str(e.value) and "PROMPT-TEXT" not in str(e.value)


@pytest.mark.parametrize("mode, limit, message", [
    ("hang", "IDLE_LIMIT", "sent nothing"),
    ("chatty", "TOTAL_LIMIT", "took longer"),
])
def test_time_limits_end_the_whole_tree(fake, monkeypatch, mode, limit, message):
    monkeypatch.setattr(writers, limit, 2.0)
    log = fake(mode)
    with pytest.raises(writers.WriterFailed, match=message):
        writers.claude_code("p" * 200_000)  # not read by the fake: must not block either
    _wait_for(log)
    _assert_quiet(log)


def test_program_that_does_not_exit_after_its_result(fake, monkeypatch):
    monkeypatch.setattr(writers, "EXIT_GRACE", 0.3)
    fake("lingers")
    start = time.monotonic()
    assert writers.claude_code("p")[0] == "echo p"
    assert time.monotonic() - start < 20


def test_missing_or_broken_program_stops_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(writers, "_command", lambda: [])
    with pytest.raises(writers.WriterStopped, match="not found"):
        writers.claude_code("p")
    monkeypatch.setattr(writers, "_command", lambda: [str(tmp_path / "gone")])
    with pytest.raises(writers.WriterStopped, match="could not be started"):
        writers.claude_code("p")


def test_ending_ragpack_ends_the_agent_and_its_children(fake, tmp_path):
    log = fake("hang")
    parent = textwrap.dedent("""
        import sys
        from ragpack import writers
        writers._command = lambda: [sys._base_executable, sys.argv[1]]
        writers.claude_code("p")
    """)
    env = {**os.environ, "PYTHONPATH": str(Path(writers.__file__).parents[1])}
    # Not the launcher of a virtual environment: on Windows it has a job object of its own, which would hide a bug.
    python = getattr(sys, "_base_executable", sys.executable)
    proc = subprocess.Popen([python, "-c", parent, str(tmp_path / "fake.py")], env=env)
    try:
        _wait_for(log)
        assert proc.poll() is None
    finally:
        proc.terminate()  # a hard kill on Windows, SIGTERM elsewhere
        proc.wait(10)
    _assert_quiet(log)


# --- finding claude ---

@pytest.fixture
def folders(tmp_path, monkeypatch):
    monkeypatch.setattr(writers, "_install_folders", lambda: [tmp_path / "installed"])
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))

    def add(folder: str, name: str) -> str:
        path = tmp_path / folder / name
        path.parent.mkdir(exist_ok=True)
        path.write_text("")
        path.chmod(0o755)
        return str(path)
    return add


def test_command_searches_path_then_install_folders(folders):
    name = "claude.exe" if writers.WINDOWS else "claude"
    assert writers._command() == []
    installed = folders("installed", name)
    assert writers._command() == [installed]
    on_path = folders("bin", name)
    assert writers._command() == [on_path]


def test_command_never_uses_the_current_folder(folders, tmp_path, monkeypatch):
    folders("repo", "claude.exe" if writers.WINDOWS else "claude")
    monkeypatch.chdir(tmp_path / "repo")
    monkeypatch.setenv("PATH", os.pathsep.join([".", "", str(tmp_path / "bin")]))
    assert writers._command() == []


@pytest.mark.skipif(not writers.WINDOWS, reason="Windows file names")
def test_command_prefers_the_exe(folders):
    shim = folders("bin", "claude.cmd")
    assert writers._command() == [shim]
    exe = folders("installed", "claude.exe")
    assert writers._command() == [exe]


# --- states ---

def test_states_in_display_order(fake):
    fake("ok")
    states = writers.states()
    assert [(s["id"], s["state"]) for s in states] == [
        ("claude-code", "ready"), ("own-model", "not-configured"), ("none", "ready")]
    assert all(set(s) == {"id", "name", "state", "hint"} and bool(s["hint"]) == (s["state"] != "ready") for s in states)
    assert ACCOUNT not in json.dumps(states)


@pytest.mark.parametrize("mode, hint", [("signed-out", "not signed in"), ("auth-old", "not signed in"),
                                        ("auth-hang", "did not answer")])
def test_claude_not_configured(fake, monkeypatch, capfd, mode, hint):
    if mode == "auth-hang":
        monkeypatch.setattr(writers, "CHECK_LIMIT", 1.0)
    fake(mode)
    s = writers.state("claude-code")
    assert s["state"] == "not-configured" and hint in s["hint"]
    assert ACCOUNT not in json.dumps(s) + "".join(capfd.readouterr())


def test_claude_not_found(monkeypatch):
    monkeypatch.setattr(writers, "_command", lambda: [])
    s = writers.state("claude-code")
    assert s["state"] == "not-found" and "Install" in s["hint"]


@pytest.mark.parametrize("saved, state", [
    ({"provider": "none"}, "not-configured"),
    ({"provider": "claude"}, "not-configured"),
    ({"provider": "claude", "api_key_set": True}, "ready"),
    ({"provider": "ollama"}, "ready"),
])
def test_own_model_state(monkeypatch, saved, state):
    monkeypatch.setattr(settings, "load", lambda: {**settings.DEFAULTS, **saved})
    s = writers.state("own-model")
    assert s["state"] == state and bool(s["hint"]) == (state != "ready")


def test_unknown_writer():
    with pytest.raises(ValueError, match="unknown writer"):
        writers.state("other")
