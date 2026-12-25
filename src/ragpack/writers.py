"""Who writes the documents: installed AI agents, the user's own model, or nobody (scan only).

Claude Code runs once per document with every tool switched off: redacted text goes in on stdin and document
text comes back, so the agent cannot run commands or read and change files. Whatever the agent prints is kept
out of the error messages, because it can hold account details or text from the prompt.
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
from collections.abc import Iterator
from pathlib import Path
from typing import IO

from ragpack import settings

WINDOWS = sys.platform == "win32"
IDLE_LIMIT = 120.0  # seconds without any event from the agent
TOTAL_LIMIT = 600.0  # seconds for one document
EXIT_GRACE = 5.0  # seconds the agent gets to exit by itself after its result
CHECK_LIMIT = 20.0  # seconds for `claude auth status` and `claude --version`

CLAUDE_ARGS = ["-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages",
               "--strict-mcp-config", "--tools", "", "--setting-sources", "", "--no-session-persistence",
               "--disable-slash-commands", "--effort", "low"]

# Set by a Claude Code session for its own children; ragpack may itself run inside one. This is a list and not
# a CLAUDE_* pattern because the user's own settings (CLAUDE_CONFIG_DIR, CLAUDE_CODE_USE_BEDROCK) must stay.
SESSION_VARS = {"CLAUDECODE", "CLAUDE_PID", "CLAUDE_AGENT_SDK_VERSION", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT"}
SESSION_PREFIXES = ("CLAUDE_CODE_CHILD_", "CLAUDE_CODE_HOST_", "CLAUDE_CODE_MESSAGING_", "CLAUDE_CODE_SESSION_",
                    "CLAUDE_CODE_STARTER_", "CLAUDE_CODE_STARTUP_")

SIGN_IN = "Run `claude` in a terminal, sign in with /login, then try again."
SIGNED_OUT = re.compile(r"not logged in|/login|invalid api key|authentication|oauth token", re.I)
# The message for a reached limit was never observed, so this follows known wordings loosely. It must not match
# limits of one request, such as the context or output token limit: those fail only one document.
USAGE_LIMIT = re.compile(r"(usage|session|hour|daily|weekly|monthly|spend\w*|opus|sonnet) limit|hit your limit"
                         r"|limit\b.*\bresets|rate.?limit|credit balance|out of (extra )?usage", re.I)
TOO_LONG = re.compile(r"prompt is too long|context (window|limit|length)", re.I)


class WriterStopped(RuntimeError):
    """No document can be written now: signed out, usage limit reached or program missing."""


class WriterFailed(RuntimeError):
    """This document failed; the next one may still work."""


# --- writers and their state ---

def _claude_state() -> tuple[str, str]:
    if not _command():
        return "not-found", "Install Claude Code from https://claude.com/claude-code, sign in, then try again."
    try:
        signed_in = _signed_in()
    except (WriterStopped, WriterFailed):
        return "not-configured", "Claude Code did not answer. Run `claude` in a terminal to check it, then try again."
    return ("ready", "") if signed_in else ("not-configured", f"Claude Code is not signed in. {SIGN_IN}")


def _own_model_state() -> tuple[str, str]:
    s = settings.load()
    if s["provider"] == "ollama" or (s["provider"] == "claude" and s["api_key_set"]):
        return "ready", ""
    if s["provider"] == "claude":
        return "not-configured", "Save a Claude API key in Settings."
    return "not-configured", "Choose Claude API or Ollama in Settings."


WRITERS = {  # in display order
    "claude-code": ("Claude Code", _claude_state),
    "own-model": ("Own model", _own_model_state),
    "none": ("Scan only", lambda: ("ready", "")),
}


def state(writer_id: str) -> dict:
    if writer_id not in WRITERS:
        raise ValueError(f"unknown writer {writer_id!r}; use one of {', '.join(WRITERS)}")
    name, check = WRITERS[writer_id]
    current, hint = check()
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


def _capture(*args: str) -> tuple[int, str]:
    with _process(list(args)) as proc:
        try:
            out, _ = proc.communicate(timeout=CHECK_LIMIT)
        except subprocess.TimeoutExpired:
            raise WriterFailed("Claude Code did not answer in time.")
        return proc.returncode, out.decode("utf-8", "replace")


def _signed_in() -> bool:
    code, out = _capture("auth", "status")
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


def _environment() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in SESSION_VARS and not k.startswith(SESSION_PREFIXES)}


def _start(command: list[str], cwd: str, job: _Job | None) -> subprocess.Popen:
    options = {"creationflags": subprocess.CREATE_NO_WINDOW} if WINDOWS else {"start_new_session": True}
    try:
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                cwd=cwd, env=_environment(), **options)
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
def _process(args: list[str]) -> Iterator[subprocess.Popen]:
    """Run claude in an empty folder; on exit from the block, end it and everything it started."""
    command = _command()
    if not command:
        raise WriterStopped("Claude Code was not found. Install it from https://claude.com/claude-code, then try again.")
    _handle_terminate()
    with tempfile.TemporaryDirectory(prefix="ragpack-", ignore_cleanup_errors=True) as cwd:
        try:
            job = _Job() if WINDOWS else None
            proc = _start([*command, *args], cwd, job)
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


# --- one document ---

def _send(stdin: IO[bytes], prompt: str) -> None:
    with contextlib.suppress(OSError, ValueError):  # the agent may exit before it has read everything
        with stdin:
            stdin.write(prompt.encode("utf-8", "replace"))


def _pump(stream: IO[bytes], put) -> None:
    with contextlib.suppress(OSError, ValueError), stream:
        for line in stream:
            put(line)
    put(None)


def _note(seen: dict, line: bytes) -> None:
    try:
        event = json.loads(line)
    except ValueError:
        return
    if not isinstance(event, dict):
        return
    if event.get("type") == "result":
        seen["result"] = event
    elif event.get("type") == "system" and event.get("subtype") == "init":
        seen["model"] = event.get("model")
    elif event.get("type") == "assistant":
        # Claude Code writes its own notices (signed out, limits) as messages of the model "<synthetic>".
        seen["notice"] = (event.get("message") or {}).get("model") == "<synthetic>"


def _read_events(lines: queue.Queue) -> dict:
    """Read until the output ends; after the result, wait only briefly for the program to exit."""
    seen = {"result": None, "model": None, "notice": False}
    deadline = time.monotonic() + TOTAL_LIMIT
    while True:
        left = deadline - time.monotonic()
        try:
            if left <= 0:
                raise queue.Empty
            line = lines.get(timeout=min(left, EXIT_GRACE if seen["result"] else IDLE_LIMIT))
        except queue.Empty:
            if seen["result"]:
                return seen
            if time.monotonic() >= deadline:
                raise WriterFailed(f"Claude Code took longer than {TOTAL_LIMIT / 60:.0f} minutes. Try this document again.")
            raise WriterFailed(f"Claude Code sent nothing for {IDLE_LIMIT:.0f} seconds. Try this document again.")
        if line is None:
            return seen
        _note(seen, line)


def _raise_error(result: dict) -> None:
    """Map an error result to a fixed message; the agent's own text is only matched, never shown."""
    text, status = str(result.get("result") or ""), result.get("api_error_status")
    if status == 401 or SIGNED_OUT.search(text):
        raise WriterStopped(f"Claude Code is not signed in. {SIGN_IN}")
    if status == 429 or USAGE_LIMIT.search(text):
        raise WriterStopped("The Claude usage limit is reached. Write the remaining documents after it resets.")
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


def _main_model(result: dict) -> str | None:
    usage = result.get("modelUsage") or {}  # can include a small helper model
    return max(usage, key=lambda m: usage[m].get("outputTokens", 0), default=None)


def claude_code(prompt: str) -> tuple[str, str | None]:
    """Send one prompt to Claude Code; return the answer and the model it reported."""
    lines: queue.Queue = queue.Queue()
    errors: collections.deque = collections.deque(maxlen=50)
    with _process(CLAUDE_ARGS) as proc:
        drain = threading.Thread(target=_pump, args=(proc.stderr, errors.append), daemon=True)
        drain.start()
        threading.Thread(target=_pump, args=(proc.stdout, lines.put), daemon=True).start()
        threading.Thread(target=_send, args=(proc.stdin, prompt), daemon=True).start()
        seen = _read_events(lines)
    result = seen["result"]
    if result is None:
        drain.join(EXIT_GRACE)
        _raise_no_result(b"".join(line for line in list(errors) if line))
    if result.get("is_error") or result.get("subtype") != "success" or seen["notice"]:
        _raise_error(result)
    if result.get("stop_reason") in ("max_tokens", "refusal"):
        raise WriterFailed("Claude Code did not give a complete answer for this document. Try it again.")
    text = str(result.get("result") or "").strip()
    if not text:
        raise WriterFailed("Claude Code returned an empty answer. Try this document again.")
    return text, seen["model"] or _main_model(result)
