"""Check at the start: can each agent write documents? No prompt is sent and nothing is stored.

The log of a failed check is the only place where agent output is shown, so it is cleaned here. The output of the
sign-in check and the answers of the agent hold account details and never get into it.
"""

import re
import subprocess
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path

from ragpack import settings, usage, writers
from ragpack.redact import redact_text, scrub_paths

MAX_LINES = 100
MAX_LINE = 300
UPDATE = "Update Claude Code, then try again."

CONTROL = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]|[^\S ]|[\x00-\x1f\x7f]")  # colors could split an address or a token
EMAIL = re.compile(r"[\w.+-]{1,64}(?:@|%40)[\w-]+(?:\.[\w-]+)+")
TOKEN = re.compile(r"(?i)\b(?:bearer|basic)\s+\S+|\bsk-[\w-]+|(?<![\w+=-])(?=[\w+=-]*\d)[\w+=-]{20,}|[\w+=-]{32,}")


class _Failed(Exception):
    def __init__(self, step: str, state: str, hint: str, log: list[str], exit_code: int | None = None) -> None:
        self.found = {"step": step, "state": state, "hint": hint, "log": log[:MAX_LINES], "exit_code": exit_code}


# --- log ---

def _without_home(text: str) -> str:
    """Hide the home folder in every spelling: with "\\", "/" or escaped, as a Git Bash or WSL path, or joined by "-"."""
    home = Path.home()
    names = [re.escape(part) for part in home.parts[1:]]
    if not names:
        return text
    drive = re.escape(home.drive[:1])
    start = rf"(?:/(?:mnt/|cygdrive/)?{drive}|{drive}:?)" if drive else ""
    flags = re.I if writers.WINDOWS else 0
    text = re.sub(start + r"[\\/-]+" + r"[\\/-]+".join(names) + r"(?!\w)", "~", text, flags=flags)
    return re.sub(rf"(?<=[\\/]){names[-1]}(?!\w)", "<user>", text, flags=flags)


def clean(output: str) -> list[str]:
    """Agent output that is safe to show: no secret, token, e-mail address, home folder or local path."""
    lines = [CONTROL.sub(" ", line) for line in output.replace("\r\n", "\n").split("\n") if line.strip()][:MAX_LINES]
    # A very long line loses its cut word too: half a token would not be recognized.
    text = "\n".join(line if len(line) <= 2000 else re.sub(r"\S*$", "", line[:2000]) for line in lines)
    text = scrub_paths(_without_home(redact_text(text)[0]))
    text = TOKEN.sub("<token>", EMAIL.sub("<email>", text))
    return [line.rstrip()[:MAX_LINE] for line in text.split("\n") if line.strip()]


def _log(step: str, args: list[str], outcome: str, output: str = "") -> list[str]:
    return [f"Failed step: {step}", f"Command: claude {subprocess.list2cmdline(args)}", outcome, *clean(output)]


# --- Claude Code ---

def _version() -> str:
    args = ["--version"]
    try:
        code, out, err = writers._capture(*args)
    except writers.WriterStopped as e:
        raise _Failed("program", "failed", str(e), _log("program", args, "The program did not start."))
    except writers.WriterFailed as e:
        raise _Failed("version", "failed", f"{e} Run `claude` in a terminal to check it.",
                      _log("version", args, "No usable answer."))
    found = re.search(r"\d+(\.\d+)+", out)
    if code or not found:
        raise _Failed("version", "failed", f"Claude Code did not give its version. {UPDATE}",
                      _log("version", args, f"Exit code: {code}", f"{err}\n{out}"), code)
    return found[0]


def _check_sign_in(answer: Callable[[], bool], profile: str) -> None:
    args = ["auth", "status"]
    try:
        signed_in = answer()
    except (writers.WriterStopped, writers.WriterFailed) as e:
        raise _Failed("sign-in", "failed", f"{e} Run `claude` in a terminal to check it.",
                      _log("sign-in", args, "No usable answer."))
    if not signed_in:
        raise _Failed("sign-in", "not-configured", writers.signed_out(profile), _log("sign-in", args, "Not signed in."))


def _check_model(model: str, listed: list[dict]) -> None:
    """Only a short name can be judged: full ids and names in a description ("Default: Sonnet") are not all listed."""
    texts = " ".join(f"{m['id']} {m['name']} {m['description']}" for m in listed).lower()
    if not listed or "claude" in model.lower() or model.lower().split("[")[0] in texts:
        return
    raise _Failed("model", "not-configured", f"Claude Code does not list the model {model}. Choose another model.",
                  ["Failed step: model", f"Default model: {model}", f"Listed: {', '.join(m['id'] for m in listed)}"])


def _probe(chosen: writers.Choice, found: dict) -> list[dict]:
    """All steps in order; the first that fails raises _Failed. Returns the models."""
    if not writers._command():
        raise _Failed("program", "not-found", writers.INSTALL,
                      ["Failed step: program", "claude is not on the PATH and not in its usual folders."])
    found["version"] = _version()
    if gone := writers.missing_profile(chosen.profile):
        raise _Failed("profile", "not-configured", gone, ["Failed step: profile", "The folder does not exist."])
    # The options of a real run, so an answer proves that this version knows them all.
    args = writers.arguments(writers.Choice(effort=chosen.effort))
    with ThreadPoolExecutor(2) as pool:
        signed_in = pool.submit(writers._signed_in, chosen.profile)
        asked = pool.submit(usage.query, args, chosen.profile)
    try:
        replies = asked.result()
    except (writers.WriterStopped, writers.WriterFailed) as e:
        raise _Failed("program", "failed", str(e), _log("program", args, "The program did not start."))
    outcome = "No answer in time." if replies.exit_code is None else f"Exit code: {replies.exit_code}"
    log = _log("version", args, outcome, replies.errors.decode("utf-8", "replace"))
    if replies.models is None and b"unknown option" in replies.errors:
        raise _Failed("version", "failed", f"Claude Code {found['version']} is not supported. {UPDATE}", log, replies.exit_code)
    _check_sign_in(signed_in.result, chosen.profile)
    if replies.models is None:
        raise _Failed("version", "failed", f"Claude Code did not answer as expected. {UPDATE}", log, replies.exit_code)
    _check_model(chosen.model, replies.models)
    found["usage"] = "ok" if usage.known(replies) else "unknown"
    return replies.models


def claude_code(chosen: writers.Choice) -> tuple[dict, list[dict]]:
    """Whether Claude Code works with this choice, and its models."""
    found, models = {"state": "ready", "hint": "", "profile": Path(chosen.profile).name}, []
    try:
        models = _probe(chosen, found)
    except _Failed as e:
        found.update(e.found)
    except OSError:  # no temporary folder, for example
        found.update(state="failed", step="program", hint="The check of Claude Code could not run. Try again.")
    return found, models


def _claude_code() -> dict:
    return claude_code(writers.choice("claude-code"))[0]


def _own_model() -> dict:
    now = writers.state("own-model")
    return {"state": now["state"], "hint": now["hint"]}


# --- all checks ---

CHECKS = {"claude-code": ("Claude Code", _claude_code), "own-model": ("Own model", _own_model)}


def _check(check_id: str, default: str) -> dict:
    name, run = CHECKS[check_id]
    return {"id": check_id, "name": name, "state": "failed", "default": check_id == default, "profile": "", "version": "",
            "usage": "unknown", "step": "", "hint": "", "log": [], "exit_code": None, **run(),
            "time": datetime.now(UTC).isoformat(timespec="seconds")}


def checks(on_check: Callable[[dict], None] | None = None) -> list[dict]:
    """Check every agent at the same time. on_check gets each result as it arrives, on the calling thread."""
    default = settings.load()["writer"]
    ids = [check_id for check_id in CHECKS if check_id != "own-model" or default == check_id]
    writers._handle_terminate()  # only possible on this thread
    results = {}
    with ThreadPoolExecutor(len(ids)) as pool:
        for future in as_completed([pool.submit(_check, check_id, default) for check_id in ids]):
            result = future.result()
            results[result["id"]] = result
            if on_check:
                on_check(result)
    return [results[check_id] for check_id in ids]
