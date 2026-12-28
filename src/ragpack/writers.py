"""Who writes the documents: installed AI agents, the user's own model, or nobody (scan only).

Claude Code runs once per document with every tool switched off: redacted text goes in on stdin and document
text comes back, so the agent cannot run commands or read and change files. The session stays open for one
correction. Whatever the agent prints is kept out of the error messages, because it can hold account details or
text from the prompt.
"""

import collections
import contextlib
import ctypes
import json
import os
import queue
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import IO, NamedTuple

from ragpack import settings

WINDOWS = sys.platform == "win32"
IDLE_LIMIT = 120.0  # seconds without any event from the agent
TOTAL_LIMIT = 600.0  # seconds for one prompt
EXIT_GRACE = 5.0  # seconds the agent gets to exit by itself after its result
CHECK_LIMIT = 20.0  # seconds for `claude auth status` and `claude --version`

AGENTS, EFFORTS = settings.AGENTS, settings.EFFORTS

CLAUDE_ARGS = ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose",
               "--include-partial-messages", "--strict-mcp-config", "--tools", "", "--setting-sources", "",
               "--no-session-persistence", "--disable-slash-commands"]

# Set by a Claude Code session for its own children; ragpack may itself run inside one. This is a list and not
# a CLAUDE_* pattern because the user's own settings (CLAUDE_CONFIG_DIR, CLAUDE_CODE_USE_BEDROCK) must stay.
SESSION_VARS = {"CLAUDECODE", "CLAUDE_PID", "CLAUDE_AGENT_SDK_VERSION", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT"}
SESSION_PREFIXES = ("CLAUDE_CODE_CHILD_", "CLAUDE_CODE_HOST_", "CLAUDE_CODE_MESSAGING_", "CLAUDE_CODE_SESSION_",
                    "CLAUDE_CODE_STARTER_", "CLAUDE_CODE_STARTUP_")

# Credentials and cloud switches that Claude Code would use instead of the account of a chosen profile.
ACCOUNT_VARS = {"ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN",
                "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY"}

INSTALL = "Install Claude Code from https://claude.com/claude-code, sign in, then try again."
SIGNED_OUT = re.compile(r"not logged in|/login|invalid api key|authentication|oauth token", re.I)
# The message for a reached limit was never observed, so this follows known wordings loosely. It must not match
# limits of one request, such as the context or output token limit: those fail only one document.
USAGE_LIMIT = re.compile(r"(usage|session|hour|daily|weekly|monthly|spend\w*|opus|sonnet) limit|hit your limit"
                         r"|limit\b.*\bresets|rate.?limit|credit balance|out of (extra )?usage", re.I)
UNKNOWN_MODEL = re.compile(r"issue with the selected model|model\b.{0,200}\b(not exist|not found|no access|not have access"
                           r"|not available|not supported)", re.I | re.S)
TOO_LONG = re.compile(r"prompt is too long|context (window|limit|length)", re.I)


class WriterStopped(RuntimeError):
    """No document can be written now: signed out, usage limit reached or program missing."""


class WriterFailed(RuntimeError):
    """This document failed; the next one may still work."""


class SessionLost(WriterFailed):
    """The session cannot take another prompt; a new one can."""


# --- choice of account, model and effort ---

@dataclass(frozen=True)
class Choice:
    profile: str = ""  # "": the default account, with the environment as it is
    model: str = ""  # "": the model Claude Code uses by default
    effort: str = "low"


def choice(agent_id: str, profile: str | None = None, model: str | None = None, effort: str | None = None) -> Choice:
    """The saved defaults of an agent, with other values for this run only. A saved profile may be gone."""
    return Choice(**settings.with_changes(agent_id, profile, model, effort))


def _has_credentials(folder: Path) -> bool | None:
    """Only tests whether the file exists. macOS keeps the credentials in its keychain, so there it is unknown."""
    return None if sys.platform == "darwin" else os.path.isfile(folder / ".credentials.json")


def profiles(agent_id: str) -> list[dict]:
    """The accounts on this computer: the default one, then the folders that hold one."""
    saved, home = settings.agent(agent_id)["profile"], Path.home()
    default = _has_credentials(Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude"))
    if not default and any(os.environ.get(name) for name in ACCOUNT_VARS):
        default = None  # signed in by the environment, if that is valid
    found = {}
    for folder in [home / ".claude", *sorted(home.glob(".claude-*")), *([Path(saved)] if saved else [])]:
        holds_account = any(os.path.isfile(folder / name) for name in (".credentials.json", ".claude.json"))
        if holds_account or str(folder) == saved:
            path = folder.resolve()
            found.setdefault(os.path.normcase(path), {"path": str(path), "name": path.name, "signed_in": _has_credentials(path)})
    return [{"path": "", "name": "Default account", "signed_in": default}, *found.values()]


def missing_profile(profile: str) -> str:
    """Why a chosen profile cannot be used, or "". Claude Code would create the folder and ask to sign in."""
    if not profile or os.path.isdir(profile):
        return ""
    return f"The profile folder {Path(profile).name} does not exist any more. Choose another profile."


def signed_out(profile: str) -> str:
    start = f"with CLAUDE_CONFIG_DIR set to the folder {Path(profile).name}" if profile else "in a terminal"
    return f"Claude Code is not signed in. Run `claude` {start}, sign in with /login, then try again."


# --- writers and their state ---

def _claude_state(chosen: Choice | None) -> tuple[str, str]:
    profile = (chosen or choice("claude-code")).profile
    if not _command():
        return "not-found", INSTALL
    if gone := missing_profile(profile):
        return "not-configured", gone
    try:
        signed_in = _signed_in(profile)
    except (WriterStopped, WriterFailed):
        return "not-configured", "Claude Code did not answer. Run `claude` in a terminal to check it, then try again."
    return ("ready", "") if signed_in else ("not-configured", signed_out(profile))


def _own_model_state(_choice: Choice | None) -> tuple[str, str]:
    s = settings.load()
    if s["provider"] == "ollama" or (s["provider"] == "claude" and s["api_key_set"]):
        return "ready", ""
    if s["provider"] == "claude":
        return "not-configured", "Save a Claude API key in Settings."
    return "not-configured", "Choose Claude API or Ollama in Settings."


WRITERS = {  # in display order
    "claude-code": ("Claude Code", _claude_state),
    "own-model": ("Own model", _own_model_state),
    "none": ("Scan only", lambda _choice: ("ready", "")),
}


def state(writer_id: str, choice: Choice | None = None) -> dict:
    """Whether a writer can be used now, with this choice or else with the saved defaults."""
    if writer_id not in WRITERS:
        raise ValueError(f"unknown writer {writer_id!r}; use one of {', '.join(WRITERS)}")
    name, check = WRITERS[writer_id]
    current, hint = check(choice)
    return {"id": writer_id, "name": name, "state": current, "hint": hint}


def states() -> list[dict]:
    return [state(writer_id) for writer_id in WRITERS]


# --- finding and checking claude ---

def _install_folders() -> list[Path]:
    home = Path.home()
    folders = [home / ".local/bin", home / ".claude/local"]
    if WINDOWS:
        roots = (("APPDATA", "npm"), ("LOCALAPPDATA", "Microsoft/WinGet/Links"))
        return folders + [Path(os.environ[var]) / sub for var, sub in roots if os.environ.get(var)]
    return [*folders, home / ".npm-global/bin", Path("/usr/local/bin"), Path("/opt/homebrew/bin")]


def _command() -> list[str]:
    """Start of the claude command line; empty when it is not installed.

    Not shutil.which: on Windows that looks in the current folder first, which can be the scanned repository."""
    on_path = [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if os.path.isabs(p)]
    for name in ("claude.exe", "claude.cmd") if WINDOWS else ("claude",):
        for folder in [*on_path, *_install_folders()]:
            if (folder / name).is_file() and os.access(folder / name, os.X_OK):
                return [str(folder / name)]
    return []


def _capture(*args: str, profile: str = "") -> tuple[int, str, str]:
    """Exit code, output and error output of a short claude command."""
    with _process(list(args), profile) as proc:
        try:
            out, err = proc.communicate(timeout=CHECK_LIMIT)
        except subprocess.TimeoutExpired:
            raise WriterFailed("Claude Code did not answer in time.")
        return proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace")


def _signed_in(profile: str = "") -> bool:
    code, out, _ = _capture("auth", "status", profile=profile)
    try:
        return bool(json.loads(out)["loggedIn"])  # the rest holds account details: never keep or show it
    except (ValueError, KeyError, TypeError):
        return code == 0


# --- process tree that cannot outlive ragpack ---

class _BasicLimits(ctypes.Structure):
    _fields_ = [("process_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", ctypes.c_uint32),
                ("min_working_set", ctypes.c_size_t), ("max_working_set", ctypes.c_size_t),
                ("active_processes", ctypes.c_uint32), ("affinity", ctypes.c_size_t),
                ("priority", ctypes.c_uint32), ("scheduling", ctypes.c_uint32)]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("basic", _BasicLimits), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]


class _Job:
    """Windows job object. Windows ends all its processes when ragpack, which holds the only handle, ends."""

    def __init__(self) -> None:
        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.CreateJobObjectW.restype = ctypes.c_void_p
        self.handle = ctypes.c_void_p(self.api.CreateJobObjectW(None, None))
        limits = _ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not self.api.SetInformationJobObject(self.handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            self.close()
            raise OSError("cannot create a job object")

    def add(self, proc: subprocess.Popen) -> None:
        if not self.api.AssignProcessToJobObject(self.handle, ctypes.c_void_p(int(proc._handle))):
            raise OSError("cannot add the process to its job object")

    def kill(self) -> None:
        self.api.TerminateJobObject(self.handle, 1)

    def close(self) -> None:
        self.api.CloseHandle(self.handle)


_running: set[int] = set()  # process groups to end on SIGTERM; not used on Windows


def _kill_group(pid: int) -> None:
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL)


def _on_terminate(signum: int, _frame: object) -> None:
    for pid in list(_running):
        _kill_group(pid)
    signal.signal(signum, signal.SIG_DFL)
    os.kill(os.getpid(), signum)


def _handle_terminate() -> None:
    """Python allows signal handlers only from the main thread; state() normally runs there before a write."""
    if (not WINDOWS and threading.current_thread() is threading.main_thread()
            and signal.getsignal(signal.SIGTERM) is signal.SIG_DFL):
        signal.signal(signal.SIGTERM, _on_terminate)


def _environment(profile: str = "") -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if k not in SESSION_VARS and not k.startswith(SESSION_PREFIXES)}
    if not profile:
        return env
    return {**{k: v for k, v in env.items() if k not in ACCOUNT_VARS}, "CLAUDE_CONFIG_DIR": profile}


def _start(command: list[str], cwd: str, profile: str, job: _Job | None) -> subprocess.Popen:
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {"start_new_session": True}
    try:
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=cwd, env=_environment(profile), **options)
    except OSError:
        raise WriterStopped("Claude Code could not be started. Run `claude` in a terminal to check it, then try again.")
    try:
        if job:
            job.add(proc)
    except OSError:
        proc.kill()  # never leave an agent running that a cancel could not stop
        raise
    return proc


@contextlib.contextmanager
def _process(args: list[str], profile: str = "") -> Iterator[subprocess.Popen]:
    """Run claude in an empty folder; on exit from the block, end it and everything it started."""
    command = _command()
    if not command:
        raise WriterStopped("Claude Code was not found. Install it from https://claude.com/claude-code, then try again.")
    if gone := missing_profile(profile):
        raise WriterStopped(gone)
    _handle_terminate()
    with tempfile.TemporaryDirectory(prefix="ragpack-", ignore_cleanup_errors=True) as cwd:
        try:
            job = _Job() if WINDOWS else None
            proc = _start([*command, *args], cwd, profile, job)
        except OSError:
            raise WriterFailed("Windows did not let ragpack control Claude Code, so it was not used. Try again.")
        _running.add(proc.pid)
        try:
            yield proc
        finally:
            if job:
                job.kill()
                job.close()
            else:
                _kill_group(proc.pid)
            proc.wait()
            _running.discard(proc.pid)


# --- messages to and from the process ---

def _send(stdin: IO[bytes], data: bytes | None) -> None:
    with contextlib.suppress(OSError, ValueError):  # the agent may exit before it has read everything
        if data is None:
            stdin.close()
        else:
            stdin.write(data)
            stdin.flush()


def _post(proc: subprocess.Popen, *messages: dict) -> None:
    """Send from a thread: the agent may write before it has read all, and both pipes would be full."""
    # ASCII only: Node also ends a line at U+2028, which JSON otherwise leaves as it is.
    data = b"".join(json.dumps(message).encode() + b"\n" for message in messages)
    threading.Thread(target=_send, args=(proc.stdin, data), daemon=True).start()


def _finish(proc: subprocess.Popen) -> int | None:
    """Close the input and let the program exit by itself; its exit code, or None if it does not exit."""
    threading.Thread(target=_send, args=(proc.stdin, None), daemon=True).start()
    try:
        return proc.wait(EXIT_GRACE)
    except subprocess.TimeoutExpired:
        return None


def _pump(stream: IO[bytes], put) -> None:
    with contextlib.suppress(OSError, ValueError), stream:
        for line in stream:
            put(line)
    put(None)


class _Output:
    """Lines of a process, read by threads so that it never waits for ragpack."""

    def __init__(self, proc: subprocess.Popen) -> None:
        self.lines: queue.Queue = queue.Queue()  # None at the end
        self._errors: collections.deque = collections.deque(maxlen=100)
        self._drain = threading.Thread(target=_pump, args=(proc.stderr, self._errors.append), daemon=True)
        self._drain.start()
        threading.Thread(target=_pump, args=(proc.stdout, self.lines.put), daemon=True).start()

    def errors(self) -> bytes:
        """The last lines of the error output; for a process that ended."""
        self._drain.join(EXIT_GRACE)
        return b"".join(line for line in list(self._errors) if line)


def event_of(line: bytes) -> dict:
    """One output line as an event; empty for anything else."""
    try:
        event = json.loads(line)
    except (ValueError, RecursionError):
        return {}
    return event if isinstance(event, dict) else {}


# --- one document ---

class Answer(NamedTuple):
    text: str
    model: str | None  # as the agent reported it
    tokens: dict | None  # {"input", "output"} of the whole session so far


def _note(seen: dict, event: dict) -> None:
    if event.get("type") == "result":
        seen["result"] = event
    elif event.get("type") == "system" and event.get("subtype") == "init":
        seen["model"] = event.get("model")
    elif event.get("type") == "assistant":
        # Claude Code writes its own notices (signed out, limits) as messages of the model "<synthetic>".
        seen["notice"] = (event.get("message") or {}).get("model") == "<synthetic>"


def _read_events(lines: queue.Queue, on_step: Callable[[str], None]) -> dict:
    """Read until the result of this prompt, or until the output ends."""
    seen = {"result": None, "model": None, "notice": False}
    deadline, receiving = time.monotonic() + TOTAL_LIMIT, False
    while not seen["result"]:
        left = deadline - time.monotonic()
        try:
            if left <= 0:
                raise queue.Empty
            line = lines.get(timeout=min(left, IDLE_LIMIT))
        except queue.Empty:
            if time.monotonic() >= deadline:
                raise WriterFailed(f"Claude Code took longer than {TOTAL_LIMIT / 60:.0f} minutes. Try this document again.")
            raise WriterFailed(f"Claude Code sent nothing for {IDLE_LIMIT:.0f} seconds. Try this document again.")
        if line is None:
            break
        event = event_of(line)
        if not receiving and event.get("type") in ("stream_event", "assistant"):
            receiving = True
            on_step("receiving")
        _note(seen, event)
    return seen


def _raise_error(result: dict, profile: str) -> None:
    """Map an error result to a fixed message; the agent's own text is only matched, never shown."""
    text, status = str(result.get("result") or ""), result.get("api_error_status")
    if status == 401 or SIGNED_OUT.search(text):
        raise WriterStopped(signed_out(profile))
    if status == 429 or USAGE_LIMIT.search(text):
        raise WriterStopped("The Claude usage limit is reached. Write the remaining documents after it resets.")
    if status == 404 or UNKNOWN_MODEL.search(text):
        raise WriterStopped("Claude Code cannot use this model. Choose another model.")
    if TOO_LONG.search(text):
        raise WriterFailed("The code for this document is too large for the model.")
    code = f" (HTTP {status})" if isinstance(status, int) else ""
    raise WriterFailed(f"Claude Code reported an error{code}. Try this document again.")


def _raise_no_result(stderr: bytes) -> None:
    if b"unknown option" in stderr:  # the same for every document, so the run stops
        with contextlib.suppress(WriterFailed):
            version = re.search(r"\d+(\.\d+)+", _capture("--version")[1])
            raise WriterStopped(f"This Claude Code version{' ' + version[0] if version else ''} is not supported. "
                                "Update Claude Code, then try again.")
    raise WriterFailed("Claude Code stopped before it finished. Try this document again.")


def _main_model(usage: dict) -> str | None:
    """The model that wrote most; the usage can include a small helper model."""
    return max(usage, key=lambda name: _count(usage[name], "outputTokens") or 0, default=None)


def _count(row: object, *keys: str) -> int | None:
    values = [row.get(key) for key in keys] if isinstance(row, dict) else [None]
    return sum(values) if all(type(v) is int and v >= 0 for v in values) else None


def _tokens(usage: dict) -> dict | None:
    """Tokens of the session so far, over all models; None when the agent does not report them in full."""
    cache = {"cacheReadInputTokens": 0, "cacheCreationInputTokens": 0}
    rows = [{**cache, **row} if isinstance(row, dict) else None for row in usage.values()]
    sent = [_count(row, "inputTokens", *cache) for row in rows]
    received = [_count(row, "outputTokens") for row in rows]
    if not rows or None in sent or None in received:
        return None
    return {"input": sum(sent), "output": sum(received)}


def arguments(choice: Choice) -> list[str]:
    return [*CLAUDE_ARGS, "--effort", choice.effort, *(["--model", choice.model] if choice.model else [])]


class ClaudeCode:
    """One session of Claude Code for one document; a second ask corrects the first answer without resending it."""

    def __init__(self, choice: Choice, on_step: Callable[[str], None] | None = None) -> None:
        self._choice, self._on_step = choice, on_step or (lambda step: None)
        self._model: str | None = None
        self._asked = False
        self._usable = True  # no prompt is waiting for its result

    def __enter__(self) -> "ClaudeCode":
        self._context = _process(arguments(self._choice), self._choice.profile)
        self._proc = self._context.__enter__()
        self._output = _Output(self._proc)
        return self

    def __exit__(self, *error: object) -> bool | None:
        if self._usable:
            _finish(self._proc)
        return self._context.__exit__(*error)

    def _check_open(self) -> None:
        """Before another prompt: drop late events of the last one and see whether the program ended."""
        with contextlib.suppress(queue.Empty):
            while self._usable:
                self._usable = self._output.lines.get_nowait() is not None
        if not self._usable:
            raise SessionLost("Claude Code ended the session.")

    def ask(self, prompt: str) -> Answer:
        """Send a prompt and wait for the answer. After a time limit or a lost session, no other ask is possible."""
        again = self._asked
        if again:
            self._check_open()
        self._asked, self._usable = True, False
        content = prompt.encode("utf-8", "replace").decode()
        _post(self._proc, {"type": "user", "message": {"role": "user", "content": content}, "parent_tool_use_id": None})
        self._on_step("sent")
        seen = _read_events(self._output.lines, self._on_step)
        if seen["result"] is None:
            if again:
                raise SessionLost("Claude Code ended the session.")
            _raise_no_result(self._output.errors())
        self._usable = True
        self._model = seen["model"] or self._model
        return self._answer(seen["result"], seen["notice"])

    def _answer(self, result: dict, notice: bool) -> Answer:
        if result.get("is_error") or result.get("subtype") != "success" or notice:
            _raise_error(result, self._choice.profile)
        if result.get("stop_reason") in ("max_tokens", "refusal"):
            raise WriterFailed("Claude Code did not give a complete answer for this document. Try it again.")
        text = str(result.get("result") or "").strip()
        if not text:
            raise WriterFailed("Claude Code returned an empty answer. Try this document again.")
        usage = result.get("modelUsage")
        usage = usage if isinstance(usage, dict) else {}
        return Answer(text, self._model or _main_model(usage), _tokens(usage))
