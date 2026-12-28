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

def read():
    """The next prompt; None when ragpack closed the input."""
    line = sys.stdin.buffer.readline()
    if not line:
        return None
    message = json.loads(line)
    assert message["type"] == "user" and message["message"]["role"] == "user"
    return message["message"]["content"]

prompt = read()
json.dump({"args": args, "prompt": prompt, "cwd": os.getcwd(), "files": os.listdir(),
           "env": {k: v for k, v in os.environ.items() if k.startswith(("CLAUDE", "ANTHROPIC"))}},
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
       modelUsage={"helper": {"inputTokens": 1, "outputTokens": 1},
                   "main-model": {"inputTokens": 10, "outputTokens": 9, "cacheReadInputTokens": 5,
                                  "cacheCreationInputTokens": 2}})
if mode == "lingers":
    time.sleep(60)
if mode == "one-answer":
    sys.exit()
say(type="assistant", message={"model": "<synthetic>"})  # late event of the first prompt
if mode == "session-hangs":
    time.sleep(60)
again = read()
if again is None:
    sys.exit()
if mode == "session-ends":
    sys.exit()
if mode == "limit-later":
    result("You've hit your limit", is_error=True)
say(type="assistant", message={"model": "main-model"})
result("again " + again, modelUsage={"main-model": {"inputTokens": 30, "outputTokens": 20}})
read()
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


def ask(prompt: str, **choice) -> writers.Answer:
    with writers.ClaudeCode(writers.Choice(**choice)) as agent:
        return agent.ask(prompt)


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


# --- one prompt ---

def test_success_returns_text_and_model(fake):
    log = fake("ok")
    prompt = "héllo ✓ " + "x" * 300_000  # larger than any pipe buffer
    assert ask(prompt) == ("echo " + prompt, "main-model", {"input": 18, "output": 10})
    assert json.loads(log.read_text())["prompt"] == prompt


def test_agent_gets_no_tools_servers_or_settings(fake):
    log = fake("ok")
    ask("secret-free prompt")
    seen = json.loads(log.read_text())
    args = seen["args"]
    assert args[args.index("--tools") + 1] == ""
    assert args[args.index("--setting-sources") + 1] == ""
    assert {"-p", "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"} <= set(args)
    assert not {"--mcp-config", "--allowedTools", "--dangerously-skip-permissions", "--add-dir"} & set(args)
    assert args[args.index("--input-format") + 1] == args[args.index("--output-format") + 1] == "stream-json"
    assert args[args.index("--effort") + 1] == "low" and "--model" not in args  # as before there was a choice
    assert "secret-free prompt" not in args
    assert seen["files"] == [] and not Path(seen["cwd"]).exists()


def test_session_markers_are_removed_but_user_settings_stay(fake, monkeypatch):
    for name in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_MESSAGING_TOKEN"):
        monkeypatch.setenv(name, "1")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "kept")
    monkeypatch.setenv("CLAUDE_CODE_USE_BEDROCK", "0")
    log = fake("ok")
    ask("p")
    names = set(json.loads(log.read_text())["env"])
    assert {"CLAUDE_CONFIG_DIR", "CLAUDE_CODE_USE_BEDROCK"} <= names
    assert not names & {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_MESSAGING_TOKEN"}


def test_parallel_calls_do_not_mix(fake, monkeypatch):
    fake("ok")
    monkeypatch.setenv("FAKE_LOG", os.devnull)
    with ThreadPoolExecutor(3) as pool:
        answers = [answer.text for answer in pool.map(ask, ["a", "b", "c"])]
    assert answers == ["echo a", "echo b", "echo c"]


@pytest.mark.parametrize("mode, text, status, message", [
    ("signed-out", "", None, "not signed in"),
    ("error", "Claude AI usage limit reached|1798201800", None, "usage limit"),
    ("error", "5-hour limit reached - resets 3pm", None, "usage limit"),
    ("error", "You've hit your limit - resets 7pm", None, "usage limit"),
    ("error", "something new", 429, "usage limit"),
    ("notice", "", None, "usage limit"),
    ("error", "There's an issue with the selected model (x). It may not exist.", None, "Choose another model"),
    ("error", "model: x was not found", 400, "Choose another model"),
    ("error", "something new", 404, "Choose another model"),
    ("old", "", None, "version 1.0.7 is not supported"),
])
def test_problems_that_stop_the_run(fake, mode, text, status, message):
    fake(mode, text, status)
    with pytest.raises(writers.WriterStopped, match=message):
        ask("p")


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
        ask("p" * 200_000)


def test_error_messages_do_not_repeat_the_agent(fake):
    fake("error", f"{ACCOUNT} cannot process PROMPT-TEXT", 500)
    with pytest.raises(writers.WriterFailed) as e:
        ask("PROMPT-TEXT")
    assert ACCOUNT not in str(e.value) and "PROMPT-TEXT" not in str(e.value)


@pytest.mark.parametrize("mode, limit, message", [
    ("hang", "IDLE_LIMIT", "sent nothing"),
    ("chatty", "TOTAL_LIMIT", "took longer"),
])
def test_time_limits_end_the_whole_tree(fake, monkeypatch, mode, limit, message):
    monkeypatch.setattr(writers, limit, 6.0)  # time for two processes to start on a busy computer
    log = fake(mode)
    with pytest.raises(writers.WriterFailed, match=message):
        ask("p" * 200_000)  # not read by the fake: must not block either
    _wait_for(log)
    _assert_quiet(log)


def test_program_that_does_not_exit_after_its_result(fake, monkeypatch):
    monkeypatch.setattr(writers, "EXIT_GRACE", 0.3)
    fake("lingers")
    start = time.monotonic()
    assert ask("p").text == "echo p"
    assert time.monotonic() - start < 20


def test_missing_or_broken_program_stops_the_run(tmp_path, monkeypatch):
    monkeypatch.setattr(writers, "_command", lambda: [])
    with pytest.raises(writers.WriterStopped, match="not found"):
        ask("p")
    monkeypatch.setattr(writers, "_command", lambda: [str(tmp_path / "gone")])
    with pytest.raises(writers.WriterStopped, match="could not be started"):
        ask("p")


def test_ending_ragpack_ends_the_agent_and_its_children(fake, tmp_path):
    log = fake("hang")
    parent = textwrap.dedent("""
        import sys
        from ragpack import writers
        writers._command = lambda: [sys._base_executable, sys.argv[1]]
        with writers.ClaudeCode(writers.Choice()) as agent:
            agent.ask("p")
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


# --- choice and session ---

def test_model_and_effort_reach_the_program(fake):
    log = fake("ok")
    ask("p", model="opus[1m]", effort="xhigh")
    args = json.loads(log.read_text())["args"]
    assert args[args.index("--model") + 1] == "opus[1m]" and args[args.index("--effort") + 1] == "xhigh"


def test_only_a_chosen_profile_replaces_the_credentials_of_the_environment(fake, monkeypatch, tmp_path):
    keys = writers.ACCOUNT_VARS
    for name in keys:
        monkeypatch.setenv(name, "x")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", "former")
    log = fake("ok")
    ask("p")
    env = json.loads(log.read_text())["env"]
    assert keys <= set(env) and env["CLAUDE_CONFIG_DIR"] == "former"
    ask("p", profile=str(tmp_path))
    env = json.loads(log.read_text())["env"]
    assert not keys & set(env) and env["CLAUDE_CONFIG_DIR"] == str(tmp_path)


def test_vanished_profile_never_starts_the_agent(fake, tmp_path):
    log = fake("ok")
    with pytest.raises(writers.WriterStopped, match="folder gone does not exist") as e:
        ask("p", profile=str(tmp_path / "gone"))
    assert str(tmp_path) not in str(e.value) and not log.exists()
    s = writers.state("claude-code", writers.Choice(profile=str(tmp_path / "gone")))
    assert s["state"] == "not-configured" and "gone" in s["hint"]


def test_second_ask_uses_the_same_session(fake):
    fake("ok")
    steps = []
    with writers.ClaudeCode(writers.Choice(), steps.append) as agent:
        first = agent.ask("long prompt")
        time.sleep(0.3)  # the late event arrives
        second = agent.ask("fix it")
    assert first.text == "echo long prompt"
    assert second == ("again fix it", "main-model", {"input": 30, "output": 20})  # cumulative: the latest value
    assert steps == ["sent", "receiving"] * 2


@pytest.mark.parametrize("mode", ["one-answer", "session-ends"])
def test_lost_session(fake, mode):
    fake(mode)
    with writers.ClaudeCode(writers.Choice()) as agent:
        assert agent.ask("p").text == "echo p"
        for _ in range(2):
            with pytest.raises(writers.SessionLost):
                agent.ask("fix it")


def test_limit_during_the_second_ask_stops_the_run(fake):
    fake("limit-later")
    with writers.ClaudeCode(writers.Choice()) as agent:
        agent.ask("p")
        with pytest.raises(writers.WriterStopped, match="usage limit"):
            agent.ask("fix it")


def test_no_ask_after_a_time_limit(fake, monkeypatch):
    fake("session-hangs")
    with writers.ClaudeCode(writers.Choice()) as agent:
        agent.ask("p")
        monkeypatch.setattr(writers, "IDLE_LIMIT", 0.5)
        with pytest.raises(writers.WriterFailed, match="sent nothing") as e:
            agent.ask("fix it")
        assert not isinstance(e.value, writers.SessionLost)
        with pytest.raises(writers.SessionLost):  # its answer could still arrive and be taken for the next one
            agent.ask("another")


@pytest.mark.parametrize("usage", [{}, {"m": None}, {"m": {"inputTokens": "9", "outputTokens": 1}},
                                   {"m": {"inputTokens": 1}}, {"m": {"inputTokens": True, "outputTokens": 1}}])
def test_tokens_unknown_when_not_reported_in_full(usage):
    assert writers._tokens(usage) is None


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


def test_sign_in_hint_names_the_chosen_profile(fake, tmp_path):
    fake("signed-out")
    folder = tmp_path / ".claude-work"
    folder.mkdir()
    hint = writers.state("claude-code", writers.Choice(profile=str(folder)))["hint"]
    assert "CLAUDE_CONFIG_DIR set to the folder .claude-work," in hint and str(tmp_path) not in hint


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
