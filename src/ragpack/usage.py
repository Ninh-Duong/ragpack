"""Models and remaining plan usage of an agent, read without a model request.

Claude Code answers control requests before any prompt is sent. Its answer also holds account details: only the
fields read here are taken out of it, and nothing is logged or stored.
"""

import math
import queue
import time
from dataclasses import dataclass
from datetime import UTC, datetime

from ragpack import settings, writers

ARGS = ["-p", "--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--strict-mcp-config",
        "--tools", "", "--setting-sources", "", "--no-session-persistence", "--disable-slash-commands"]
REQUESTS = ("initialize", "get_usage")  # the position is the request id

NO_ANSWER = "Claude Code did not answer. Run `claude` in a terminal to check it, then try again."
NOT_SUPPORTED = "This Claude Code version does not report usage. A newer Claude Code can show it: update it, then refresh."
NOT_READ = "Claude Code could not read the usage. Try again later."
NO_LIMITS = "Claude Code reported no limits for this account."
UNKNOWN_FORM = "Claude Code reported its limits in a form that ragpack does not know."

NAMES = {"session": "Session", "five_hour": "5 hours", "seven_day": "Week", "weekly": "Week",
         "weekly_all": "Week, all models"}
# Shares of a limit that are used, 0 to 100. Not `utilization`: that can be a fraction, and a wrong value is worse than none.
PERCENT_KEYS = ("percent", "used_percentage")


@dataclass
class Replies:
    """What one short agent process answered; None: no answer."""
    models: list[dict] | None = None
    limits: list[dict] | None = None
    hint: str = NO_ANSWER  # why there are no limits
    errors: bytes = b""
    exit_code: int | None = None


# --- validation of what the agent sends ---

def _text(value: object, length: int) -> str:
    if not isinstance(value, str):
        return ""
    return "".join(c if c.isprintable() else " " for c in value).strip()[:length]


def _models(rows: object) -> list[dict]:
    found = []
    for row in rows if isinstance(rows, list) else []:
        row = row if isinstance(row, dict) else {}
        model, name = _text(row.get("value"), 200), _text(row.get("displayName"), 80)
        if not settings.MODEL.fullmatch(model) or model.startswith("cc-update-required") or "(disabled)" in name.lower():
            continue
        levels = row.get("supportedEffortLevels")
        levels = levels if isinstance(levels, list) else []
        found.append({"id": model, "name": name or model, "description": _text(row.get("description"), 200),
                      "efforts": [effort for effort in settings.EFFORTS if effort in levels]})
    return found


def _left(row: dict) -> int | None:
    used = next((row[key] for key in PERCENT_KEYS if row.get(key) is not None), None)
    if type(used) not in (int, float) or not math.isfinite(used):
        return None
    return round(min(max(100 - used, 0), 100))


def _resets_at(value: object) -> str | None:
    try:
        if type(value) in (int, float):
            at = datetime.fromtimestamp(value, UTC)
        else:
            at = datetime.fromisoformat(value)
            at = at.astimezone(UTC) if at.tzinfo else at.replace(tzinfo=UTC)
    except (TypeError, ValueError, OverflowError, OSError):
        return None
    return at.isoformat(timespec="seconds")


def _label(scope: object) -> str:
    """The model a limit is for: a text, or an object that holds one."""
    for _ in range(3):
        if not isinstance(scope, dict):
            break
        scope = next((scope[key] for key in ("label", "display_name", "name", "model") if scope.get(key)), None)
    return _text(scope, 40)


def _limit_name(kind: str, label: str) -> str:
    if kind in NAMES and not label:
        return NAMES[kind]
    base = next((prefix for prefix in ("seven_day", "five_hour", "weekly", "session") if kind.startswith(prefix)), "")
    label = label or kind[len(base):].replace("_", " ").strip().capitalize()
    return ", ".join(part for part in (NAMES.get(base, ""), label) if part) or "Limit"


def _limits(rate_limits: object) -> list[dict]:
    """Rows of {"limits": [...]}, a bare list, or windows by name such as {"five_hour": {...}}."""
    rows = rate_limits.get("limits", rate_limits) if isinstance(rate_limits, dict) else rate_limits
    if isinstance(rows, dict):
        rows = [{"kind": kind, **row} for kind, row in rows.items() if isinstance(row, dict)]
    found = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not {*PERCENT_KEYS, "utilization", "resets_at"} & set(row):
            continue
        kind = next((text for key in ("kind", "name", "group") if (text := _text(row.get(key), 40))), "")
        found.append({"name": _limit_name(kind, _label(row.get("scope") or row.get("label"))),
                      "left": _left(row), "resets_at": _resets_at(row.get("resets_at"))})
    return found


# --- the process ---

def _keep(replies: Replies, answer: dict) -> None:
    body = answer.get("response") if answer.get("subtype") == "success" else None
    body = body if isinstance(body, dict) else None
    if answer.get("request_id") == "0":
        replies.models = None if body is None else _models(body.get("models"))
    elif body is None:
        replies.hint = NOT_SUPPORTED if "unsupported" in str(answer.get("error")).lower() else NOT_READ
    else:
        replies.limits = _limits(body.get("rate_limits"))
        replies.hint = NO_LIMITS if not body.get("rate_limits") else UNKNOWN_FORM


def _read(lines: queue.Queue, replies: Replies) -> bool:
    """Read both answers; False when the time is over first."""
    deadline, waiting = time.monotonic() + writers.CHECK_LIMIT, {"0", "1"}
    while waiting:
        left = deadline - time.monotonic()
        try:
            line = lines.get(timeout=left) if left > 0 else b""
        except queue.Empty:
            return False
        if left <= 0:
            return False
        if line is None:
            break
        event = writers.event_of(line)
        answer = event.get("response") if event.get("type") == "control_response" else None
        if isinstance(answer, dict) and answer.get("request_id") in ("0", "1"):
            waiting.discard(answer["request_id"])
            _keep(replies, answer)
    return True


def query(args: list[str], profile: str) -> Replies:
    """Ask for models and usage in one process. No prompt is sent, so no model request can happen."""
    replies = Replies()
    with writers._process(args, profile) as proc:
        output = writers._Output(proc)
        writers._post(proc, *({"type": "control_request", "request_id": str(i), "request": {"subtype": subtype}}
                              for i, subtype in enumerate(REQUESTS)))
        if _read(output.lines, replies):
            replies.exit_code = writers._finish(proc)
    replies.errors = output.errors()
    if replies.hint == NO_ANSWER and b"unknown option" in replies.errors:
        replies.hint = NOT_SUPPORTED
    return replies


def known(replies: Replies) -> bool:
    return any(limit["left"] is not None for limit in replies.limits or [])


def read(agent_id: str, profile: str = "") -> dict:
    """Models and limits of one profile. A problem of the agent gives the state "unknown" and a hint."""
    if agent_id not in settings.AGENTS:
        raise ValueError(f"unknown agent {agent_id!r}; use one of {', '.join(settings.AGENTS)}")
    try:
        replies = query(ARGS, profile)
    except (RuntimeError, OSError) as e:  # the messages of a writer are fixed sentences, those of the system are not
        replies = Replies(hint=str(e) if isinstance(e, RuntimeError) else NO_ANSWER)
    ok = known(replies)
    return {"id": agent_id, "profile": profile, "state": "ok" if ok else "unknown", "hint": "" if ok else replies.hint,
            "read_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "limits": replies.limits or [], "models": replies.models or []}
