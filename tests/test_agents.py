"""The five sources of models, tested with fake programs, a fake SDK and a fake server (never the real ones)."""

import contextlib
import json
import re
import sys
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from ragpack import agents, chat_tools, health, settings, writers
from ragpack.writers import Choice, SessionLost, WriterFailed, WriterStopped

ACCOUNT = "person@example.invalid"
ODD = 'é ✓ \u2028 \U0001f4a1 "x" %PATH% \\ \ud800'  # the last one is half a character
SENT = ODD.replace("\ud800", "?")
CONVERSATION = "0f8fad5b-d9cb-469f-a165-70867728950e"
AGENTS = ("claude-code", "antigravity", "codex")

COMMON = '''
import json, os, subprocess, sys, time
mode, log, args = os.environ["FAKE_MODE"], os.environ["FAKE_LOG"], sys.argv[1:]

def note(**what):
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(what) + "\\n")

def say(event):
    sys.stdout.buffer.write(json.dumps(event, ensure_ascii=False).encode() + b"\\n"); sys.stdout.buffer.flush()

def read():
    line = sys.stdin.buffer.readline()
    return json.loads(line) if line else sys.exit()

def files():
    return {os.path.relpath(os.path.join(d, n)).replace(os.sep, "/"): open(os.path.join(d, n), encoding="utf-8").read()
            for d, _, names in os.walk(".") for n in names}

def in_turn(count):
    """What happens in every program after a prompt arrived."""
    if mode == "hang":
        subprocess.Popen([sys.executable, "-c", BEAT, log + ".beat"]); time.sleep(60)
    if mode == "one-answer" and count > 1:
        sys.exit()
    if mode == "exits":
        print("person@example.invalid", file=sys.stderr); sys.exit(3)
    return {"signed-out": "Please log in: run /login person@example.invalid",
            "limit": "usage limit reached for person@example.invalid",
            "no-model": "unknown model x: model x not found", "error": "strange person@example.invalid"}.get(mode)

BEAT = "import sys,time\\nfor _ in range(600):\\n open(sys.argv[1],'a').write('x'); time.sleep(0.05)"
note(args=args, cwd=os.getcwd(), env=sorted(os.environ))
if mode == "check-hangs":
    time.sleep(60)
'''

CLAUDE = COMMON + '''
if args == ["--version"]:
    print("2.1.0 (Claude Code)"); sys.exit()
if args == ["auth", "status"]:
    print(json.dumps({"loggedIn": mode != "signed-out", "email": "person@example.invalid"})); sys.exit()
if mode == "old":
    print("error: unknown option '--system-prompt-file'", file=sys.stderr); sys.exit(1)
count = polls = 0
while True:
    message = read()
    if message["type"] == "control_request":
        kind, body = message["request"]["subtype"], {}
        if kind == "initialize":
            body = {"models": [{"value": "opus", "displayName": "Opus", "supportedEffortLevels": ["low", "max"]}]}
        if kind == "mcp_status":
            polls += 1
            status = "pending" if polls < 3 or mode == "never-connects" else "failed" if mode == "server-fails" else "connected"
            body = {"mcpServers": [{"name": "ragpack-chat", "status": status}]}
            if mode == "other-server":
                body["mcpServers"].append({"name": "mail", "status": "connected"})
        answer = {"request_id": message["request_id"], "subtype": "success", "response": body}
        say({"type": "control_response", "response": answer})
        continue
    count += 1
    note(prompt=message["message"]["content"], polls=polls, files=files())
    tools = {"extra-tool": ["mcp__ragpack-chat__search", "Bash"], "no-tools": []}.get(mode, ["mcp__ragpack-chat__search"])
    say({"type": "system", "subtype": "init", "model": "main", "tools": tools})
    problem = in_turn(count)
    if problem:
        say({"type": "result", "subtype": "success", "is_error": True, "result": problem}); continue
    for i in range(12 if mode == "many-tools" else 1):
        say({"type": "assistant", "message": {"model": "main", "content": [
            {"type": "tool_use", "id": str(i), "name": "mcp__ragpack-chat__search", "input": {}}]}})
        if mode == "slow-tool":
            time.sleep(2)
        say({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": str(i), "content": "\\u2028"}]}})
    say({"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "thinking"}}})
    say({"type": "stream_event", "event": {"type": "content_block_start", "content_block": {"type": "text"}}})
    say({"type": "result", "subtype": "success", "result": "" if mode == "empty" else "echo " + message["message"]["content"],
         "modelUsage": {"main": {"inputTokens": 10 * count, "outputTokens": count}}})
'''

AGY = COMMON + '''
if args == ["models"]:
    if mode == "signed-out":
        print("Error: please log in as person@example.invalid", file=sys.stderr); sys.exit(1)
    if mode == "broken":
        sys.exit(1)
    print("Fetching available models...", file=sys.stderr)
    for row in ("a-high\\tModel A (High)", "a-xhigh\\tModel A (XHigh)", "a-low\\tModel A (Low)", "planner\\tPlanner (B)",
                "--x\\tBad"):
        print(row)
    sys.exit()
if args[0] == "conversations":
    sys.exit(mode == "clean-fails")
model = args[args.index("--model") + 1] if "--model" in args else "default"
say({"event": "init", "conversation_id": "0f8fad5b-d9cb-469f-a165-70867728950e",
     "init": {"model": model, "agent": "default" if mode == "other-agent" else args[args.index("--agent") + 1]}})
count = 0
while True:
    text = read()["message"]["content"]
    count += 1
    note(prompt=text, files=files())
    problem = in_turn(count)
    if problem:
        say({"event": "result", "result": {"status": "ERROR", "response": "", "error": problem}}); continue
    for i in range(12 if mode == "many-tools" else 1):
        tool = "run_command" if mode == "extra-tool" else "mcp_ragpack-chat_search"
        step = {"step_type": "tool", "step_index": i, "tool_name": tool}
        say({"event": "step_update", "step_update": {**step, "state": "ACTIVE"}})
        if mode == "slow-tool":
            time.sleep(2)
        say({"event": "step_update", "step_update": {**step, "state": "DONE", "output": "\\u2028"}})
    if mode != "empty":
        say({"event": "step_update", "step_update": {"step_type": "agent_response", "text_delta": "e"}})
    say({"event": "result", "result": {"status": "SUCCESS", "response": "" if mode == "empty" else "echo " + text,
         "usage": {"input_tokens": 6 * count, "cache_read_tokens": 4 * count, "output_tokens": count}}})
'''

CODEX = COMMON + '''
count = 0
def item(method, **what):
    say({"method": "item/" + method, "params": {"item": what}})

while True:
    message = read()
    method, params, polls = message.get("method"), message.get("params"), 0
    note(method=method, params=params, error=message.get("error"))
    if method == "initialize":
        say({"id": message["id"], "result": {}})
    elif method == "account/read":
        account = None if mode == "signed-out" else {"type": "x"}
        say({"id": message["id"], "result": {"account": account, "requiresOpenaiAuth": True}})
    elif method == "model/list":
        say({"id": message["id"], "result": {"data": [
            {"model": "m", "displayName": "M",
             "supportedReasoningEfforts": [{"reasoningEffort": "high"}, {"reasoningEffort": "low"}]},
            {"model": "old", "hidden": True}]}})
    elif method == "thread/start":
        say({"id": message["id"], "result": {"thread": {"id": "t"}, "model": "m"}})
    elif method == "mcpServerStatus/list":
        tools = {} if mode == "never-connects" else {"search": {}}
        other = [{"name": "mail", "tools": {"send": {}}}] if mode == "other-server" else []
        say({"id": message["id"], "result": {"data": [{"name": "ragpack-chat", "tools": tools}, *other]}})
    elif method == "turn/start":
        count += 1
        text = params["input"][0]["text"]
        note(prompt=text)
        say({"id": message["id"], "result": {"turn": {"status": "inProgress"}}})
        problem = in_turn(count)
        if problem:
            info = {"limit": "usageLimitExceeded", "signed-out": "unauthorized"}.get(mode)
            say({"method": "turn/completed", "params": {"turn": {"status": "failed", "error": {
                "message": "strange" if info else problem, "codexErrorInfo": info}}}}); continue
        if mode == "extra-tool":
            item("started", type="commandExecution", id="1")
        say({"id": 99, "method": "item/fileChange/requestApproval", "params": {}})
        for i in range(12 if mode == "many-tools" else 1):
            item("started", type="mcpToolCall", server="ragpack-chat", id=str(i))
            if mode == "slow-tool":
                time.sleep(2)
            item("completed", type="mcpToolCall", server="ragpack-chat", id=str(i))
        say({"method": "item/agentMessage/delta", "params": {}})
        item("completed", type="agentMessage", id="a", text="" if mode == "empty" else "echo " + text)
        say({"method": "thread/tokenUsage/updated", "params": {"tokenUsage": {"total": {
            "inputTokens": 10 * count, "outputTokens": count}}}})
        say({"method": "turn/completed", "params": {"turn": {"status": "completed"}}})
'''


class Toolbox:
    def __init__(self, folder: Path) -> None:
        self.ledger, self.calls, self.result = folder / "ledger.jsonl", [], "found " + ODD

    def specs(self) -> list[dict]:
        return [{"name": "search", "description": "Search it.", "input_schema": {"type": "object", "properties": {}}}]

    def call(self, name: str, arguments: dict, room: int | None = None) -> str:
        self.calls.append((name, arguments))
        return self.result if room is None or len(json.dumps(self.result)) <= room else chat_tools.NO_ROOM

    def server(self) -> list[str]:
        return ["tools\\a b\\py's \"q\".exe", "-m", "x", "é: #1", "two words"]


@pytest.fixture
def toolbox(tmp_path) -> Toolbox:
    return Toolbox(tmp_path)


@pytest.fixture
def program(tmp_path, monkeypatch):
    """Use the fake program of a source in the given mode; returns a function that gives what it noted."""
    log = tmp_path / "log"
    monkeypatch.setenv("FAKE_LOG", str(log))
    monkeypatch.setenv(agents.TRY_CODEX, "1")
    for name, owner, text in (("_command", writers, CLAUDE), ("_agy", agents, AGY), ("_codex", agents, CODEX)):
        script = tmp_path / f"{name}.py"
        script.write_text(text, encoding="utf-8")
        monkeypatch.setattr(owner, name, lambda script=script: [sys.executable, str(script)])

    def use(mode: str = "ok"):
        monkeypatch.setenv("FAKE_MODE", mode)
        return lambda key: [row[key] for line in log.read_text(encoding="utf-8").splitlines() if key in (row := json.loads(line))]
    return use


def _ask(source: str, toolbox: Toolbox, prompt: str = "p", choice: Choice | None = None) -> writers.Answer:
    with agents.session(source, choice or Choice(), "Rules", toolbox) as s:
        return s.ask(prompt)


# --- programs ---

@pytest.mark.parametrize("source", AGENTS)
def test_two_asks_in_one_session(program, toolbox, source):
    noted, steps = program(), []
    with agents.session(source, Choice(model="m", effort="high"), "Rules é", toolbox, steps.append) as s:
        first, second = s.ask(ODD), s.ask("fix it")
    assert first.text == "echo " + SENT and first.tokens == {"input": 10, "output": 1}
    assert second.text == "echo fix it" and second.tokens == {"input": 20, "output": 2}  # of the whole session
    assert noted("prompt") == [SENT, "fix it"]
    assert steps == ["sent", "writing"] * 2
    assert first.model == {"claude-code": "main", "antigravity": "m-high", "codex": "m"}[source]
    assert all(not Path(cwd).exists() for cwd in noted("cwd"))


def test_claude_code_waits_for_the_server_and_gets_only_its_tools(program, toolbox):
    noted = program()
    _ask("claude-code", toolbox)
    assert noted("polls") == [3]
    [args], [files] = noted("args"), noted("files")
    assert args[args.index("--tools") + 1] == "" and args[args.index("--allowedTools") + 1] == "mcp__ragpack-chat__*"
    assert {"--strict-mcp-config", "--no-session-persistence"} <= set(args) and "Rules" not in args
    assert files["instructions.md"] == "Rules"
    command, *rest = toolbox.server()
    assert json.loads(files["mcp.json"]) == {"mcpServers": {"ragpack-chat": {"type": "stdio", "command": command, "args": rest}}}


def test_antigravity_agent_file(program, toolbox):
    noted = program()
    _ask("antigravity", toolbox)
    [(name, text)] = noted("files")[0].items()
    assert name == ".agents/agents/ragpack-chat.md"
    front, body = text.split("\n---\n")
    for line in ("excludeDefaultComponents: true", "tools: []", "inheritMcp: false", "inheritCustomizations: false",
                 "commandExecutionPolicy: off", "mainAgent: true", "  - name: ragpack-chat"):
        assert line in front.splitlines()
    values = dict(re.findall(r"(?m)^    (command|args): (.*)$", front))
    assert [json.loads(values["command"]), *json.loads(values["args"])] == toolbox.server()  # JSON is YAML here
    assert body.startswith("Rules") and 'ToolName "search": Search it.' in body and '{"type": "object"' in body
    args = noted("args")[0]
    assert json.loads(args[args.index("--settings") + 1]) == {"permissions": {"allow": ["mcp(ragpack-chat/*)"]}}


@pytest.mark.parametrize("mode", ["ok", "clean-fails", "hang", "limit"])
def test_antigravity_removes_only_its_own_conversation(program, toolbox, monkeypatch, mode):
    noted = program(mode)
    with agents.session("antigravity", Choice(), "", toolbox) as s:
        monkeypatch.setattr(writers, "IDLE_LIMIT", 0.5)
        if mode in ("hang", "limit"):
            with pytest.raises(RuntimeError):
                s.ask("p")
        else:
            s.ask("p")
    assert noted("args")[1:] == [["conversations", "clean", "--yes", CONVERSATION]]


@pytest.mark.parametrize("model, effort, sent", [
    ("a", "xhigh", "a-xhigh"), ("a-low", "high", "a-low"), ("planner", "", "planner"), ("", "low", None)])
def test_antigravity_model_holds_the_effort(program, toolbox, model, effort, sent):
    noted = program()
    _ask("antigravity", toolbox, choice=Choice(model=model, effort=effort))
    args = noted("args")[0]
    assert (args[args.index("--model") + 1] if "--model" in args else None) == sent


def test_antigravity_refuses_a_long_prompt(program, toolbox):
    noted = program()
    with agents.session("antigravity", Choice(), "", toolbox) as s:
        with pytest.raises(WriterFailed, match="too large"):
            s.ask("é" * 75_001)
        assert s.ask("p").text == "echo p"  # nothing was sent, so the session is fine
    assert noted("prompt") == ["p"]


def test_codex_is_restricted(program, toolbox):
    noted = program()
    _ask("codex", toolbox, choice=Choice(model="m", effort="high"))
    args = noted("args")[0]
    assert {"features.shell_tool=false", "features.unified_exec=false", "web_search=disabled"} <= set(args)
    sent = {method: params for method, params in zip(noted("method"), noted("params"), strict=True)}
    start = sent["thread/start"]
    assert (start["sandbox"], start["approvalPolicy"], start["ephemeral"]) == ("read-only", "never", True)
    server = start["config"]["mcp_servers.ragpack-chat"]
    assert [server["command"], *server["args"]] == toolbox.server()
    assert sent["turn/start"]["effort"] == "high" and start["model"] == "m"
    assert [e for e in noted("error") if e] == [{"code": -32601, "message": "not supported"}]  # no approval is given


@pytest.mark.parametrize("source", AGENTS)
def test_no_other_account_from_the_environment(program, toolbox, monkeypatch, source, tmp_path):
    for name in agents.ACCOUNT_VARS | {"CLAUDECODE"}:
        monkeypatch.setenv(name, "x")
    noted = program()
    _ask(source, toolbox, choice=Choice(profile=str(tmp_path) if source == "claude-code" else ""))
    left = {name.upper() for name in noted("env")[0]}
    assert "CLAUDECODE" not in left and not left & (writers.ACCOUNT_VARS if source == "claude-code" else agents.ACCOUNT_VARS)


@pytest.mark.parametrize("source", AGENTS)
@pytest.mark.parametrize("mode, error, message", [
    ("signed-out", WriterStopped, "not signed in"), ("limit", WriterStopped, "usage limit"),
    ("no-model", WriterStopped, "Choose another model"), ("error", WriterFailed, "reported an error"),
    ("empty", WriterFailed, "empty answer"), ("exits", WriterFailed, "Try again"),
    ("extra-tool", WriterStopped, "not ragpack's"),
])
def test_problems_while_answering(program, toolbox, source, mode, error, message):
    program(mode)
    with pytest.raises(error, match=message) as e:
        _ask(source, toolbox)
    assert ACCOUNT not in str(e.value)


@pytest.mark.parametrize("source, mode, message", [
    ("claude-code", "never-connects", "could not connect"), ("claude-code", "server-fails", "could not connect"),
    ("claude-code", "no-tools", "could not connect"), ("claude-code", "other-server", "not ragpack's"),
    ("claude-code", "old", "not supported"), ("antigravity", "other-agent", "not ragpack's"),
    ("codex", "never-connects", "could not connect"), ("codex", "other-server", "not ragpack's"),
])
def test_no_answer_without_exactly_ragpacks_tools(program, toolbox, monkeypatch, source, mode, message):
    if mode == "never-connects":
        monkeypatch.setattr(agents, "SERVER_LIMIT", 6.0)
    noted = program(mode)
    with pytest.raises(RuntimeError, match=message):
        _ask(source, toolbox)
    assert mode == "no-tools" or not noted("prompt")
    assert not Path(noted("cwd")[0]).exists()


@pytest.mark.parametrize("source", AGENTS)
def test_hanging_agent_is_ended_with_its_children(program, toolbox, monkeypatch, tmp_path, source):
    noted, beat = program("hang"), tmp_path / "log.beat"
    with agents.session(source, Choice(), "", toolbox) as s:
        monkeypatch.setattr(writers, "IDLE_LIMIT", 3.0)
        with pytest.raises(WriterFailed, match="sent nothing"):
            s.ask("p")
        with pytest.raises(SessionLost):
            s.ask("p")
        end = time.monotonic() + 15
        while not beat.exists():
            assert time.monotonic() < end, "the child did not start"
            time.sleep(0.05)
    size = beat.stat().st_size
    time.sleep(0.5)
    assert beat.stat().st_size == size and not Path(noted("cwd")[0]).exists()


@pytest.mark.parametrize("source", AGENTS)
@pytest.mark.parametrize("mode", ["slow-tool", "many-tools"])
def test_tools_may_take_time(program, toolbox, monkeypatch, source, mode):
    program(mode)
    with agents.session(source, Choice(), "", toolbox) as s:
        if mode == "slow-tool":
            monkeypatch.setattr(writers, "IDLE_LIMIT", 1.0)
        assert s.ask("p").text == "echo p"


@pytest.mark.parametrize("source", AGENTS)
def test_session_that_ends_after_the_first_answer(program, toolbox, source):
    program("one-answer")
    with agents.session(source, Choice(), "", toolbox) as s:
        s.ask("p")
        for _ in range(2):
            with pytest.raises(SessionLost):
                s.ask("fix it")


@pytest.mark.parametrize("source, owner, name", [("claude-code", writers, "_command"), ("antigravity", agents, "_agy"),
                                                 ("codex", agents, "_codex")])
def test_program_not_installed(program, toolbox, monkeypatch, source, owner, name):
    monkeypatch.setattr(owner, name, list)
    with pytest.raises(WriterStopped, match="not found"):
        _ask(source, toolbox)
    [found] = agents.sources(only=source)
    assert found["state"] == "not-found" and found["hint"]


def test_programs_never_come_from_the_current_folder(tmp_path, monkeypatch):
    for name in ("agy", "agy.exe", "codex", "codex.exe", "codex.cmd"):
        (tmp_path / name).write_text("")
        (tmp_path / name).chmod(0o755)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    monkeypatch.setenv("PATH", ".")
    for name in ("LOCALAPPDATA", "APPDATA"):
        monkeypatch.delenv(name, raising=False)
    assert agents._agy() == [] or not agents._agy()[0].startswith(str(tmp_path))
    assert agents._codex() == [] or not agents._codex()[0].startswith(str(tmp_path))


# --- choice ---

def test_invalid_choices(toolbox, tmp_path):
    for source, choice in (("other", Choice()), ("antigravity", Choice(model="--x")), ("antigravity", Choice(effort="huge")),
                           ("antigravity", Choice(profile=str(tmp_path)))):
        with pytest.raises(ValueError):
            _ask(source, toolbox, choice=choice)
    with pytest.raises(ValueError, match="unknown source"):
        agents.sources(only="other")


def test_file_problem_does_not_show_a_path(program, toolbox, monkeypatch, tmp_path):
    program()
    monkeypatch.setattr(writers.tempfile, "tempdir", str(tmp_path / "gone"))
    with pytest.raises(WriterFailed, match="temporary file") as e:
        _ask("claude-code", toolbox)
    assert str(tmp_path) not in str(e.value)


# --- Claude API ---

class APIProblem(Exception):
    def __init__(self, status: int | None, text: str = "strange " + ACCOUNT) -> None:
        super().__init__(text)
        if status:
            self.status_code = status


def _block(kind: str, **more):
    return types.SimpleNamespace(type=kind, **more)


def _reply(text: str = "", tool: bool = False, stop: str = "", output: int | None = 1):
    content = [_block("thinking")] + [_block("text", text=text)] * bool(text)
    if tool:
        content.append(_block("tool_use", id="c", name="search", input={"queries": [ODD]}))
    usage = types.SimpleNamespace(input_tokens=1, output_tokens=output, cache_read_input_tokens=2,
                                  cache_creation_input_tokens=None)
    stop = stop or ("tool_use" if tool else "end_turn")
    return types.SimpleNamespace(content=content, usage=usage, model="served", stop_reason=stop)


@pytest.fixture
def api(monkeypatch):
    """A fake SDK: `use(reply)` takes a function from the request to a reply or an error; returns the requests."""
    levels = {effort: types.SimpleNamespace(supported=effort in ("low", "high")) for effort in settings.EFFORTS}
    able = types.SimpleNamespace(effort=types.SimpleNamespace(**levels))
    models = [types.SimpleNamespace(id="big", display_name="Big", capabilities=able),
              types.SimpleNamespace(id="small", display_name="Small", capabilities=None)]
    monkeypatch.setattr(settings, "api_key", lambda: "key")
    monkeypatch.setattr(settings, "load", lambda: {**settings.DEFAULTS, "api_key_set": True})

    def use(reply=lambda request: _reply("hi"), listed=lambda: models):
        requests = []

        class Stream:
            def __init__(self, **request):
                json.dumps(request["messages"], ensure_ascii=False, default=str).encode()  # as the SDK sends it
                requests.append({**request, "messages": list(request["messages"])})
                self.reply = reply(requests[-1])
                if isinstance(self.reply, Exception):
                    raise self.reply

            def __enter__(self):
                return self

            def __exit__(self, *error):
                pass

            def __iter__(self):
                return iter(types.SimpleNamespace(type="content_block_start", content_block=b) for b in self.reply.content)

            def get_final_message(self):
                return self.reply

        def listing(*_model):
            found = listed()
            if isinstance(found, Exception):
                raise found
            return next((m for m in found if m.id in _model), models[1]) if _model else found

        client = types.SimpleNamespace(models=types.SimpleNamespace(list=listing, retrieve=listing),
                                       beta=types.SimpleNamespace(messages=types.SimpleNamespace(stream=Stream)))
        monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=lambda **kw: client))
        return requests
    return use


def test_api_loop(api, toolbox):
    requests, steps = api(lambda r: _reply("looking", tool=True) if len(r["messages"]) == 1 else _reply("answer")), []
    with agents.session("claude-api", Choice(model="big", effort="high"), "Rules", toolbox, steps.append) as s:
        first = s.ask(ODD)
        assert s.ask("fix it").tokens == {"input": 9, "output": 3}
    assert first == ("answer", "served", {"input": 6, "output": 2})
    assert toolbox.calls == [("search", {"queries": [ODD]})]
    assert steps == ["sent", "writing", "writing", "sent", "writing"]
    [result] = requests[1]["messages"][2]["content"]
    assert result["content"] == "found " + SENT and not result["is_error"] and result["tool_use_id"] == "c"
    assert requests[0]["messages"][0]["content"] == SENT and requests[0]["system"] == "Rules"
    assert requests[0]["output_config"] == {"effort": "high"} and requests[0]["tools"] == toolbox.specs()


def test_api_stops_after_eight_rounds(api, toolbox):
    requests = api(lambda r: _reply("so far") if "tool_choice" in r else _reply(tool=True))
    assert _ask("claude-api", toolbox).text == "so far"
    assert len(toolbox.calls) == 8 and len(requests) == 9
    assert requests[-1]["tool_choice"] == {"type": "none"} and requests[-1]["tools"]


def test_api_effort_only_where_the_model_has_it(api, toolbox):
    requests = api()
    _ask("claude-api", toolbox, choice=Choice(model="small", effort="low"))
    assert "output_config" not in requests[0]


@pytest.mark.parametrize("reply, error, message", [
    (APIProblem(401), WriterStopped, "does not accept the key"), (APIProblem(429), WriterStopped, "limit"),
    (APIProblem(404), WriterStopped, "Choose another model"), (APIProblem(400, "prompt is too long"), WriterFailed, "too large"),
    (APIProblem(400, "your credit balance is too low"), WriterStopped, "limit"), (APIProblem(500), WriterFailed, "HTTP 500"),
    (APIProblem(None), WriterFailed, "could not be reached"), (_reply(stop="refusal"), WriterFailed, "declined"),
    (_reply("cut", stop="max_tokens"), WriterFailed, "complete answer"), (_reply(), WriterFailed, "empty answer"),
])
def test_api_problems(api, toolbox, reply, error, message):
    api(lambda request: reply)
    with agents.session("claude-api", Choice(), "", toolbox) as s:
        with pytest.raises(error, match=message) as e:
            s.ask("p")
        assert ACCOUNT not in str(e.value)
        with pytest.raises(SessionLost):
            s.ask("fix it")


def test_api_time_limit_and_unknown_tokens(api, toolbox, monkeypatch):
    api(lambda request: _reply("x", output=None))
    assert _ask("claude-api", toolbox).tokens is None
    monkeypatch.setattr(writers, "TOTAL_LIMIT", -1.0)
    with pytest.raises(WriterFailed, match="took longer"):
        _ask("claude-api", toolbox)


def test_api_source(api, monkeypatch):
    api()
    [found] = agents.sources(only="claude-api")
    assert found["state"] == "ready"
    assert [(m["id"], m["efforts"]) for m in found["models"]] == [("big", ["low", "high"]), ("small", [])]
    for status, state in ((401, "not-configured"), (500, "failed"), (None, "failed")):
        api(listed=lambda status=status: APIProblem(status))
        [found] = agents.sources(only="claude-api")
        assert found["state"] == state and found["hint"] and ACCOUNT not in found["hint"]
    monkeypatch.setitem(sys.modules, "anthropic", None)  # not installed
    assert agents.sources(only="claude-api")[0]["state"] == "not-configured"
    monkeypatch.setattr(settings, "load", lambda: settings.DEFAULTS)
    assert "API key" in agents.sources(only="claude-api")[0]["hint"]


# --- Ollama ---

@pytest.fixture
def ollama(monkeypatch):
    """A fake Ollama on this computer: `use(chat)` takes a function from the request to lines or an HTTP status."""
    shown = {"tooled": {"capabilities": ["completion", "tools"]}, "plain": {"capabilities": ["completion"]},
             "cloud": {"capabilities": ["tools"], "remote_host": "https://example.invalid"}}
    requests, state = [], {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status, lines):
            self.send_response(status)
            self.end_headers()
            with contextlib.suppress(OSError):  # ragpack did not wait
                for line in lines:
                    self.wfile.write(json.dumps(line).encode() + b"\n")

        def do_GET(self):
            self._send(200, [{"models": [{"name": name} for name in shown]}])

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            if self.path == "/api/show":
                return self._send(200 if body["model"] in shown else 404, [shown.get(body["model"], {})])
            requests.append(body)
            answer = state["chat"](body)
            self._send(*((answer, [{"error": ACCOUNT}]) if isinstance(answer, int) else (200, answer)))

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
    settings.set_value("ollama_url", f"http://127.0.0.1:{server.server_port}/")
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")  # must not be used

    def use(chat):
        state["chat"] = chat
        return requests
    yield use
    server.shutdown()
    server.server_close()


def _line(text: str = "", tool: bool = False, **more) -> dict:
    calls = {"tool_calls": [{"function": {"name": "search", "arguments": {"queries": ["x"]}}}]} if tool else {}
    return {"message": {"role": "assistant", "content": text, **calls}, "done": False, **more}


END = {"message": {"content": ""}, "done": True, "done_reason": "stop", "prompt_eval_count": 5, "eval_count": 2}
TOOLED = Choice(model="tooled", effort="")


def test_ollama_loop(ollama, toolbox):
    requests = ollama(lambda body: [_line(tool=True), END] if body["messages"][-1]["role"] == "user"
                      else [_line("an"), _line("swer"), END])
    steps = []
    with agents.session("ollama", TOOLED, "Rules", toolbox, steps.append) as s:
        assert s.ask(ODD) == ("answer", "tooled", {"input": 10, "output": 4})
    assert steps == ["sent", "writing"] and toolbox.calls == [("search", {"queries": ["x"]})]
    assert [m["role"] for m in requests[1]["messages"]] == ["system", "user", "assistant", "tool"]
    assert requests[1]["messages"][1]["content"] == SENT and requests[1]["messages"][3]["content"] == "found " + SENT


def test_ollama_stops_after_eight_rounds_and_keeps_to_its_window(ollama, toolbox):
    toolbox.result = "x" * 30_000
    requests = ollama(lambda b: [_line(tool=True), END] if "tools" in b else [_line("so far"), END])
    assert _ask("ollama", toolbox, choice=TOOLED).text == "so far"
    assert len(toolbox.calls) == 8 and len(requests) == 9
    results = [m["content"] for m in requests[-1]["messages"] if m["role"] == "tool"]
    assert results.count(chat_tools.NO_ROOM) == 6 and requests[-1]["options"]["num_ctx"] == 25600
    with pytest.raises(WriterFailed, match="too large"):
        _ask("ollama", toolbox, "x" * 90_000, TOOLED)


@pytest.mark.parametrize("answer, error, message", [
    ([END], WriterFailed, "empty answer"), ([_line("cut")], WriterFailed, "complete answer"),
    ([_line("cut"), {**END, "done_reason": "length"}], WriterFailed, "complete answer"),
    ([{"error": ACCOUNT}], WriterFailed, "reported an error"), (["text"], WriterFailed, "stopped"),
    (429, WriterStopped, "limit"), (500, WriterFailed, "HTTP 500"),
])
def test_ollama_problems(ollama, toolbox, answer, error, message):
    ollama(lambda body: answer)
    with pytest.raises(error, match=message) as e:
        _ask("ollama", toolbox, choice=TOOLED)
    assert ACCOUNT not in str(e.value)


def test_ollama_hanging(ollama, toolbox, monkeypatch):
    ollama(lambda body: time.sleep(3) or [END])
    monkeypatch.setattr(writers, "TOTAL_LIMIT", 0.5)
    with pytest.raises(WriterFailed, match="in time"):
        _ask("ollama", toolbox, choice=TOOLED)


@pytest.mark.parametrize("model, message", [("gone", "does not have this model"), ("plain", "cannot use tools"),
                                            ("cloud", "cannot use tools")])
def test_ollama_models_that_cannot_be_used(ollama, toolbox, model, message):
    requests = ollama(lambda body: [END])
    with pytest.raises(WriterStopped, match=message):
        _ask("ollama", toolbox, choice=Choice(model=model))
    assert requests == []


def test_ollama_source(ollama):
    [found] = agents.sources(only="ollama")
    assert (found["state"], found["provider"], found["note"]) == ("ready", "this computer", "Not tried with a real model yet")
    assert [(m["id"], m["efforts"]) for m in found["models"]] == [("tooled", [])]


@pytest.mark.parametrize("url, provider, state", [
    ("http://localhost:1", "this computer", "not-found"), ("http://[::1]:1", "this computer", "not-found"),
    ("file:///etc/x", "Ollama", "not-configured"), ("http://localhost.example.invalid", "localhost.example.invalid", "not-found"),
    ("http://[bad", "Ollama", "not-configured")])
def test_ollama_provider_is_this_computer_only_for_a_loopback_address(url, provider, state):
    settings.set_value("ollama_url", url)
    [found] = agents.sources(only="ollama")
    assert (found["provider"], found["state"]) == (provider, state) and found["hint"]


# --- the check of all sources ---

FIELDS = {"id", "name", "provider", "state", "hint", "note", "profiles", "models"}


def test_all_sources_without_a_prompt(program, monkeypatch):
    noted, seen = program(), []
    settings.set_value("ollama_url", "http://127.0.0.1:1")
    found = agents.sources(lambda source: seen.append((source["id"], threading.current_thread())))
    assert tuple(s["id"] for s in found) == agents.SOURCES and all(set(s) == FIELDS for s in found)
    assert {i for i, _ in seen} == set(agents.SOURCES) and {t for _, t in seen} == {threading.current_thread()}
    assert [s["state"] for s in found] == ["ready", "ready", "ready", "not-configured", "not-found"]
    assert [s["provider"] for s in found] == ["Anthropic", "Google", "OpenAI", "Anthropic", "this computer"]
    assert found[0]["profiles"][0]["path"] == "" and found[0]["models"][0]["efforts"] == ["low", "max"]
    assert [(m["id"], m["name"], m["efforts"]) for m in found[1]["models"]] == [
        ("a", "Model A", ["low", "high", "xhigh"]), ("planner", "Planner (B)", [])]
    assert [(m["id"], m["efforts"]) for m in found[2]["models"]] == [("m", ["low", "high"])]
    assert not noted("prompt") and ACCOUNT not in json.dumps(found)


@pytest.mark.parametrize("source, mode, state", [
    ("claude-code", "signed-out", "not-configured"), ("antigravity", "signed-out", "not-configured"),
    ("codex", "signed-out", "not-configured"), ("antigravity", "broken", "failed"), ("claude-code", "check-hangs", "failed"),
    ("antigravity", "check-hangs", "failed"), ("codex", "check-hangs", "failed")])
def test_sources_with_a_problem(program, monkeypatch, source, mode, state):
    if mode == "check-hangs":
        monkeypatch.setattr(writers, "CHECK_LIMIT", 1.0)
        monkeypatch.setattr(writers, "IDLE_LIMIT", 1.0)
    program(mode)
    [found] = agents.sources(only=source)
    assert found["state"] == state and found["hint"] and found["models"] == [] and ACCOUNT not in json.dumps(found)


def test_codex_is_hidden_until_it_is_released(program, toolbox, monkeypatch):
    monkeypatch.delenv(agents.TRY_CODEX)
    [found] = agents.sources(only="codex")
    assert found["state"] == "hidden" and "not released" in found["hint"]
    with pytest.raises(WriterStopped, match="not released"):
        _ask("codex", toolbox)


def test_broken_check_does_not_hide_the_others(monkeypatch):
    monkeypatch.setattr(health, "claude_code", lambda choice: 1 / 0)
    [found] = agents.sources(only="claude-code")
    assert found["state"] == "failed" and "could not run" in found["hint"]
