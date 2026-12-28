"""Models and usage, read from a fake agent program (never the real one)."""

import json
import sys

import pytest

from ragpack import usage, writers

ACCOUNT = "person@example.invalid"
MODELS = [
    {"value": "default", "displayName": "Default (recommended)", "description": "Sonnet",
     "supportedEffortLevels": ["low", "max"]},
    {"value": "opus", "displayName": "Opus", "description": "x" * 500,
     "supportedEffortLevels": ["max", "ultracode", "xhigh", "low", 3]},
    {"value": "haiku", "displayName": "Haiku\x1b", "supportedEffortLevels": None},
    {"value": "cc-update-required-1", "displayName": "New"}, {"value": "later", "displayName": "Later (disabled)"},
    {"value": "--mcp-config", "displayName": "Option"}, "text", None,
]

FAKE = '''
import json, os, sys, time

mode, args = os.environ["FAKE_MODE"], sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps([args, os.environ.get("CLAUDE_CONFIG_DIR")]) + "\\n")
if mode == "hang":
    time.sleep(60)
if args == ["--version"]:
    if mode == "broken":
        print("Error in " + os.environ["FAKE_NOISE"], file=sys.stderr); sys.exit(7)
    print("2.1.0 (Claude Code)"); sys.exit()
if args == ["auth", "status"]:
    print(json.dumps({"loggedIn": mode != "signed-out", "email": "person@example.invalid"}))
    print("person@example.invalid", file=sys.stderr); sys.exit(mode == "signed-out")
print("warning for person@example.invalid", file=sys.stderr, flush=True)
if mode == "old":
    print("error: unknown option '--effort' " + os.environ["FAKE_NOISE"], file=sys.stderr); sys.exit(1)
if mode == "exits":
    sys.exit(3)

def answer(request, subtype, **more):
    print("noise"); print(json.dumps({"type": "control_response",
                                      "response": {"request_id": request["request_id"], "subtype": subtype, **more}}), flush=True)

for line in sys.stdin:
    message = json.loads(line)
    assert message["type"] == "control_request", "a prompt would cost usage"
    if message["request"]["subtype"] == "initialize":
        if mode == "no-initialize":
            answer(message, "error", error="Unsupported person@example.invalid"); continue
        answer(message, "success", response={"models": json.loads(os.environ["FAKE_MODELS"]),
                                             "account": {"email": "person@example.invalid"}})
        if mode == "half":
            sys.exit(1)
    elif mode == "no-usage":
        answer(message, "error", error="Unsupported control request subtype: get_usage")
    elif mode == "usage-error":
        answer(message, "error", error="HTTP 500 for person@example.invalid")
    else:
        answer(message, "success", response={"subscription_type": "person@example.invalid",
                                             "rate_limits": json.loads(os.environ["FAKE_LIMITS"])})
'''


@pytest.fixture
def agent(tmp_path, monkeypatch):
    """Use the fake program in the given mode; returns a function that gives its calls."""
    script, log = tmp_path / "fake.py", tmp_path / "calls"
    script.write_text(FAKE, encoding="utf-8")
    monkeypatch.setattr(writers, "_command", lambda: [sys.executable, str(script)])
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.delenv("CLAUDE_CONFIG_DIR", raising=False)

    def use(mode: str = "ok", limits: object = None, models: object = MODELS, noise: str = ""):
        for name, value in (("MODE", mode), ("LIMITS", json.dumps(limits)), ("MODELS", json.dumps(models)), ("NOISE", noise)):
            monkeypatch.setenv(f"FAKE_{name}", value)
        return lambda: [json.loads(line) for line in log.read_text().splitlines()]
    return use


def test_models_and_limits_from_one_process(agent, tmp_path, capfd):
    calls = agent(limits={"limits": [{"kind": "session", "percent": 19, "resets_at": "2027-01-02T03:04:05Z"}]})
    r = usage.read("claude-code", str(tmp_path))
    assert set(r) == {"id", "profile", "state", "hint", "read_at", "limits", "models"}
    assert (r["id"], r["profile"], r["state"], r["hint"]) == ("claude-code", str(tmp_path), "ok", "")
    assert r["limits"] == [{"name": "Session", "left": 81, "resets_at": "2027-01-02T03:04:05+00:00"}]
    assert [(m["id"], m["name"], m["efforts"]) for m in r["models"]] == [
        ("default", "Default (recommended)", ["low", "max"]), ("opus", "Opus", ["low", "xhigh", "max"]), ("haiku", "Haiku", [])]
    assert len(r["models"][1]["description"]) == 200
    assert calls() == [[usage.ARGS, str(tmp_path)]]
    assert ACCOUNT not in json.dumps(r) + "".join(capfd.readouterr())


@pytest.mark.parametrize("limits, expected", [
    ({"limits": [{"kind": "weekly_all", "percent": 0}, {"kind": "weekly_scoped", "percent": 40, "scope": {"model": "Opus"}}]},
     [("Week, all models", 100), ("Week, Opus", 60)]),
    ([{"name": "monthly", "percent": 12.6}, "text", {"severity": "x"}], [("Monthly", 87)]),
    ({"five_hour": {"used_percentage": 130}, "seven_day": {"used_percentage": -5}, "seven_day_opus": {"percent": 50},
      "other": None},
     [("5 hours", 0), ("Week", 100), ("Week, Opus", 50)]),
    ({"limits": [{"kind": "session", "percent": None}, {"kind": "weekly_all", "percent": True}, {"percent": 1}]},
     [("Session", None), ("Week, all models", None), ("Limit", 99)]),
    ({"limits": [{"kind": "k" * 500, "percent": float("nan")}]}, [("K" + "k" * 39, None)]),
    ({"five_hour": {"utilization": 0.19, "resets_at": None}}, [("5 hours", None)]),  # a share or a percentage: not clear
])
def test_shapes_of_limits(limits, expected):
    assert [(row["name"], row["left"]) for row in usage._limits(limits)] == expected


@pytest.mark.parametrize("limits", [None, "text", 3, [], {}, {"limits": None}, {"limits": "x"}, {"a": 1}])
def test_no_limits_in_an_unknown_shape(limits):
    assert usage._limits(limits) == []


@pytest.mark.parametrize("value, expected", [
    (1798201800, "2026-12-25T12:30:00+00:00"), ("2027-01-02T03:04:05+07:00", "2027-01-01T20:04:05+00:00"),
    ("2027-01-02T03:04:05", "2027-01-02T03:04:05+00:00"), ("soon", None), (None, None), (True, None), (1e300, None),
    (float("nan"), None), ({}, None),
])
def test_reset_time(value, expected):
    assert usage._resets_at(value) == expected


@pytest.mark.parametrize("mode, limits, hint, models", [
    ("no-usage", None, "newer Claude Code", 3),
    ("usage-error", None, "could not read the usage", 3),
    ("ok", None, "reported no limits", 3),
    ("ok", {"five_hour": {"utilization": 19}}, "does not know", 3),
    ("half", None, "did not answer", 3),
    ("no-initialize", None, "reported no limits", 0),
    ("exits", None, "did not answer", 0),
    ("old", None, "newer Claude Code", 0),
    ("hang", None, "did not answer", 0),
])
def test_unknown_usage(agent, monkeypatch, capfd, mode, limits, hint, models):
    if mode == "hang":
        monkeypatch.setattr(writers, "CHECK_LIMIT", 1.0)
    agent(mode, limits)
    r = usage.read("claude-code")
    assert r["state"] == "unknown" and hint in r["hint"] and len(r["models"]) == models
    assert all(row["left"] is None for row in r["limits"])
    assert ACCOUNT not in json.dumps(r) + "".join(capfd.readouterr())


@pytest.mark.parametrize("models", [None, "x", {"a": 1}, [{}], [{"value": 3}]])
def test_damaged_model_list(agent, models):
    agent(models=models)
    assert usage.read("claude-code")["models"] == []


def test_program_or_profile_missing(agent, tmp_path, monkeypatch):
    agent()
    r = usage.read("claude-code", str(tmp_path / "gone"))
    assert r["state"] == "unknown" and "folder gone does not exist" in r["hint"]
    monkeypatch.setattr(writers, "_command", lambda: [])
    r = usage.read("claude-code")
    assert r["state"] == "unknown" and "not found" in r["hint"] and r["models"] == []


def test_unknown_agent():
    with pytest.raises(ValueError, match="unknown agent"):
        usage.read("other")
