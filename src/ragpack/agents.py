"""The sources of models that answer questions, with ragpack's tools and nothing else.

Claude Code, Antigravity and Codex run their own loop and reach the tools through an MCP server. For the Claude API
and Ollama ragpack runs the loop. Text in a tool result comes from a repository and is not trusted: what matters is
that no other tool exists. As in writers.py, no error message repeats what a program or a server said.
"""

import contextlib
import http.client
import ipaddress
import json
import os
import queue
import re
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.parse import urlsplit

from ragpack import health, programs, settings, usage, writers
from ragpack.writers import Answer, Choice, SessionLost, WriterFailed, WriterStopped

SERVER = "ragpack-chat"  # not "ragpack": the user can have a server with that name
SERVER_LIMIT = 45.0  # seconds until an agent has connected ragpack's tool server
ROUNDS = 8  # rounds of tool calls for one prompt, where ragpack runs the loop
TRY_CODEX = "RAGPACK_TRY_CODEX"
NO_TOKENS = {"input": 0, "output": 0}

# Keys and switches that an agent would use instead of the account it is signed in with.
ACCOUNT_VARS = writers.ACCOUNT_VARS | {
    "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_APPLICATION_CREDENTIALS", "GOOGLE_CLOUD_PROJECT",
    "GOOGLE_GENAI_USE_VERTEXAI", "OPENAI_API_KEY", "OPENAI_BASE_URL", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN"}

NOT_SIGNED_IN = re.compile(r"(sign|log)(ged)?[ -]?(in|out)\b|unauthenticated|unauthorized", re.I)
LIMIT = re.compile(rf"{writers.USAGE_LIMIT.pattern}|quota|resource.?exhausted", re.I)
NO_MODEL = re.compile(rf"{writers.UNKNOWN_MODEL.pattern}|(unknown|invalid|unsupported) model", re.I | re.S)


def _no_tools(name: str) -> WriterFailed:
    return WriterFailed(f"{name} could not connect to ragpack's tools. Try again.")


def _other_tools(name: str) -> WriterStopped:
    return WriterStopped(f"{name} offered or used a tool that is not ragpack's, so ragpack ended it.")


def _reported(name: str, text: str, sign_in: str) -> RuntimeError:
    """The fixed error for a message of an agent, which is only matched."""
    if LIMIT.search(text):
        return WriterStopped(f"The usage limit of {name} is reached. Try again after it resets.")
    if NO_MODEL.search(text):
        return WriterStopped(f"{name} cannot use this model. Choose another model.")
    if NOT_SIGNED_IN.search(text):
        return WriterStopped(sign_in)
    if writers.TOO_LONG.search(text):
        return WriterFailed("The text is too large for the model.")
    return WriterFailed(f"{name} reported an error. Try again.")


def _agent_environment() -> dict[str, str]:
    return {k: v for k, v in writers._without_session().items() if k not in ACCOUNT_VARS}


class _Steps:
    """Tells the caller "writing" when the text of an answer starts, and again after a tool was used."""

    def __init__(self, on_step: Callable[[str], None]) -> None:
        self._on_step, self._writing = on_step, False
        self.running: set = set()  # tool calls without a result

    def text(self) -> None:
        if not self._writing:
            self._writing = True
            self._on_step("writing")

    def tool(self, call: object) -> None:
        self._writing = False
        self.running.add(call)

    def reset(self) -> None:
        self._writing = False
        self.running.clear()


# --- Claude Code ---

class _ClaudeCode(writers.ClaudeCode):
    def __init__(self, choice: Choice, instructions: str, toolbox, on_step: Callable[[str], None]) -> None:
        # The writer also reports "receiving", which can be a thought or a tool call.
        super().__init__(choice, lambda step: on_step(step) if step == "sent" else None)
        self._steps = _Steps(on_step)
        self._tools = {f"mcp__{SERVER}__{spec['name']}" for spec in toolbox.specs()}
        command, *args = toolbox.server()
        self._files = {"instructions.md": instructions, "mcp.json": json.dumps(
            {"mcpServers": {SERVER: {"type": "stdio", "command": command, "args": args}}})}

    def _run(self) -> contextlib.AbstractContextManager[subprocess.Popen]:
        # Files, because a long command line fails on Windows. They replace the instructions for a coding agent.
        args = [*writers.arguments(self._choice), "--mcp-config", "mcp.json", "--allowedTools", f"mcp__{SERVER}__*",
                "--system-prompt-file", "instructions.md"]
        return writers._process(args, self._choice.profile, self._files)

    def _prepare(self) -> None:
        """Wait for the tool server: asked before it is connected, the model makes up results."""
        deadline, count = time.monotonic() + SERVER_LIMIT, 0
        self._control("initialize", "start")
        self._control("mcp_status", "0")
        while (left := deadline - time.monotonic()) > 0:
            try:
                line = self._output.lines.get(timeout=left)
            except queue.Empty:
                break
            if line is None:
                self._raise_no_result()
            event = writers.event_of(line)
            answer = event.get("response") if event.get("type") == "control_response" else None
            if not isinstance(answer, dict) or answer.get("request_id") != str(count):
                continue
            if self._connected(answer):
                return
            time.sleep(0.2)
            count += 1
            self._control("mcp_status", str(count))
        raise _no_tools(self.name)

    def _control(self, subtype: str, request_id: str) -> None:
        writers._post(self._proc, {"type": "control_request", "request_id": request_id, "request": {"subtype": subtype}})

    def _connected(self, answer: dict) -> bool:
        if answer.get("subtype") != "success":
            raise WriterStopped("This Claude Code version cannot be used for the chat. Update Claude Code, then try again.")
        body = answer.get("response")
        rows = body.get("mcpServers") if isinstance(body, dict) else None
        servers = {row.get("name"): row.get("status") for row in rows or [] if isinstance(row, dict)}
        if set(servers) - {SERVER}:
            raise _other_tools(self.name)
        if servers.get(SERVER) not in (None, "pending", "connected"):
            raise _no_tools(self.name)
        return servers.get(SERVER) == "connected"

    def _busy(self) -> bool:
        return bool(self._steps.running)

    def _read(self) -> dict | None:
        self._steps.reset()
        return super()._read()

    def _look(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "system" and event.get("subtype") == "init":
            tools = {str(tool) for tool in event.get("tools") or []}
            if tools - self._tools:
                raise _other_tools(self.name)
            if tools != self._tools:
                raise _no_tools(self.name)
        elif kind == "stream_event":
            inner = event.get("event") or {}
            if inner.get("type") == "content_block_start" and (inner.get("content_block") or {}).get("type") == "text":
                self._steps.text()
        elif kind in ("assistant", "user"):
            content = (event.get("message") or {}).get("content")
            for block in content if isinstance(content, list) else []:
                if block.get("type") == "tool_use":
                    self._steps.tool(block.get("id"))
                elif block.get("type") == "tool_result":
                    self._steps.running.discard(block.get("tool_use_id"))


def _claude_code_source() -> dict:
    # The profile only: the default model of the writer says nothing about the chat.
    found, models = health.claude_code(Choice(profile=settings.agent("claude-code")["profile"]))
    return {"state": found["state"], "hint": found["hint"], "models": models, "profiles": writers.profiles("claude-code")}


# --- Antigravity ---

AGY = "Antigravity"
AGY_SIGN_IN = "Antigravity is not signed in. Run `agy login` in a terminal, then try again."
AGY_PROMPT = 150_000  # bytes; the program cuts a prompt at about 192,000 without an error
AGY_ARGS = ["--input-format", "stream-json", "--output-format", "stream-json", "--no-server", "--disable-slash-commands",
            "--agent", SERVER, "--settings", json.dumps({"permissions": {"allow": [f"mcp({SERVER}/*)"]}})]
# What the restricted agent has beside ragpack's tools. None of it reads, writes or runs anything of the user.
AGY_TOOLS = {"call_mcp_tool", "list_resources", "read_resource", "manage_task"}
EFFORT_SUFFIX = re.compile(rf"(.+)-({'|'.join(settings.EFFORTS)})")
CONVERSATION = re.compile(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


def _agy() -> list[str]:
    home = Path.home()
    if writers.WINDOWS:
        local = os.environ.get("LOCALAPPDATA")
        return programs.find(("agy.exe",), [Path(local) / "agy/bin"] if local else [])
    return programs.find(("agy",), [home / ".local/bin", Path("/usr/local/bin"), Path("/opt/homebrew/bin")])


def _capture_agy(*args: str) -> tuple[int, str, str]:
    with writers.run_tree([*_agy(), *args], _agent_environment(), AGY) as proc:
        return writers._communicate(proc, AGY)


def _quoted(text: str) -> str:
    """A double-quoted YAML text; JSON's escapes are the same, except for pairs of surrogates."""
    return json.dumps(text, ensure_ascii=False)


def _agent_file(instructions: str, toolbox) -> str:
    """Antigravity does not tell the model which tools a server has, so the instructions do."""
    command, *args = toolbox.server()
    tools = "\n".join(f"- ToolName {_quoted(spec['name'])}: {spec['description']}\n"
                      f"  Schema of Arguments: {json.dumps(spec['input_schema'])}" for spec in toolbox.specs())
    return f"""---
name: {SERVER}
description: Answers questions about a repository
mainAgent: true
excludeDefaultComponents: true
tools: []
inheritCustomizations: false
inheritMcp: false
commandExecutionPolicy: off
mcpServers:
  - name: {SERVER}
    command: {_quoted(command)}
    args: [{", ".join(map(_quoted, args))}]
---
{instructions}

## How to call the tools

The repository is only reachable through the MCP server "{SERVER}".
Call its tools with call_mcp_tool, ServerName "{SERVER}", and one of these:
{tools}
"""


class _Antigravity(writers.Session):
    name = AGY

    def __init__(self, choice: Choice, instructions: str, toolbox, on_step: Callable[[str], None]) -> None:
        super().__init__(on_step)
        self._steps, self._choice = _Steps(on_step), choice
        self._files = {f".agents/agents/{SERVER}.md": _agent_file(instructions, toolbox)}
        self._tools = AGY_TOOLS | {f"mcp_{SERVER}_{spec['name']}" for spec in toolbox.specs()}
        self._conversations: set[str] = set()

    @contextlib.contextmanager
    def _run(self) -> Iterator[subprocess.Popen]:
        command, model = _agy(), self._choice.model
        if not command:
            raise WriterStopped("Antigravity was not found. Install it, then try again.")
        if model and self._choice.effort and not EFFORT_SUFFIX.fullmatch(model):
            model = f"{model}-{self._choice.effort}"
        args = [*AGY_ARGS, *(["--model", model] if model else [])]
        try:
            with writers.run_tree([*command, *args], _agent_environment(), AGY, self._files) as proc:
                yield proc
        finally:
            for conversation in self._conversations:  # it holds the prompt and is kept without a limit
                with contextlib.suppress(RuntimeError, OSError):
                    _capture_agy("conversations", "clean", "--yes", conversation)

    def _prepare(self) -> None:
        """Without its agent file the program would run its default agent, which can read and write files."""
        for event in writers.events(self._output.lines, AGY):
            self._keep_conversation(event)
            if event.get("event") == "init":
                if (event.get("init") or {}).get("agent") != SERVER:
                    raise _other_tools(AGY)
                self._model = usage._text((event.get("init") or {}).get("model"), 200) or None
                return
            if event.get("event") == "result":
                self._answer(event.get("result") or {})
        self._raise_no_result()

    def _keep_conversation(self, event: dict) -> None:
        for holder in (event, event.get("result")):
            conversation = holder.get("conversation_id") if isinstance(holder, dict) else None
            if isinstance(conversation, str) and CONVERSATION.fullmatch(conversation):
                self._conversations.add(conversation)

    def _message(self, content: str) -> dict:
        return {"event": "user", "message": {"content": content}}

    def ask(self, prompt: str) -> Answer:
        if len(prompt.encode("utf-8", "replace")) > AGY_PROMPT:
            raise WriterFailed("The text is too large for Antigravity. Ask a shorter question or start a new chat.")
        return super().ask(prompt)

    def _read(self) -> dict | None:
        self._steps.reset()
        for event in writers.events(self._output.lines, AGY, lambda: bool(self._steps.running)):
            self._keep_conversation(event)
            step = event.get("step_update")
            if event.get("event") == "result":
                return event.get("result") or {}
            if isinstance(step, dict):
                self._look(step)
        return None

    def _look(self, step: dict) -> None:
        if step.get("step_type") == "tool":
            if step.get("tool_name") not in self._tools:
                raise _other_tools(AGY)
            if step.get("state") == "ACTIVE":
                self._steps.tool(step.get("step_index"))
            else:
                self._steps.running.discard(step.get("step_index"))
        elif step.get("step_type") == "agent_response" and step.get("text_delta"):
            self._steps.text()

    def _raise_no_result(self) -> None:
        raise _reported(AGY, self._output.errors().decode("utf-8", "replace"), AGY_SIGN_IN)

    def _answer(self, result: dict) -> Answer:
        if result.get("status") != "SUCCESS":
            raise _reported(AGY, str(result.get("error") or ""), AGY_SIGN_IN)
        text = str(result.get("response") or "").strip()
        if not text:  # also when a tool call was refused: the status is SUCCESS then
            raise WriterFailed("Antigravity returned an empty answer. Try again.")
        used = result.get("usage")
        # Already the sum of the whole session. Its input_tokens leave out what was read from a cache.
        return Answer(text, self._model, _tokens(writers._count(used, "input_tokens", "cache_read_tokens"),
                                                 writers._count(used, "output_tokens")))


def _tokens(sent: int | None, received: int | None, before: dict | None = NO_TOKENS) -> dict | None:
    """Tokens with those used before; one unknown part makes the sum unknown."""
    if before is None or sent is None or received is None:
        return None
    return {"input": before["input"] + sent, "output": before["output"] + received}


def _agy_models(output: str) -> list[dict]:
    """One row per model: the program lists "<model>-<effort>" with the name "<name> (<Effort>)"."""
    found: dict[str, dict] = {}
    for line in output.splitlines():
        model, tab, name = line.partition("\t")
        if not tab or not settings.MODEL.fullmatch(model):
            continue
        name = usage._text(name, 80) or model
        parts = EFFORT_SUFFIX.fullmatch(model)
        if parts:
            model, name = parts[1], re.sub(r"\s*\([^()]*\)$", "", name)
        row = found.setdefault(model, {"id": model, "name": name, "description": "", "efforts": []})
        row["efforts"] += [parts[2]] if parts else []
    for row in found.values():
        row["efforts"].sort(key=settings.EFFORTS.index)
    return list(found.values())


def _antigravity_source() -> dict:
    if not _agy():
        return {"state": "not-found", "hint": "Install Antigravity from https://antigravity.google, sign in, then try again."}
    code, out, err = _capture_agy("models")
    models = _agy_models(out)
    if code == 0 and models:
        return {"state": "ready", "models": models, "note": "Your own Antigravity servers start too, but cannot be used."}
    if NOT_SIGNED_IN.search(f"{err}\n{out}"):
        return {"state": "not-configured", "hint": AGY_SIGN_IN}
    return {"state": "failed", "hint": "Antigravity did not list its models. Run `agy models` in a terminal to check it."}


# --- Codex: built from its documentation, never tried with the real program ---

CODEX = "Codex"
CODEX_SIGN_IN = "Codex is not signed in. Run `codex login` in a terminal, then try again."
CODEX_ARGS = ["app-server", *(part for setting in (
    "features.shell_tool=false", "features.unified_exec=false", "features.apps=false", "features.hooks=false",
    "features.plugins=false", "features.multi_agent=false", "features.view_image=false", "features.memories=false",
    "web_search=disabled", "project_doc_max_bytes=0") for part in ("-c", setting))]
CODEX_ITEMS = {"userMessage", "agentMessage", "reasoning", "plan", "contextCompaction", "mcpToolCall"}


def _codex() -> list[str]:
    folders = [Path.home() / ".local/bin", Path("/usr/local/bin"), Path("/opt/homebrew/bin")]
    if writers.WINDOWS:
        folders = [Path(os.environ[var]) / sub for var, sub in (("APPDATA", "npm"),) if os.environ.get(var)]
    return programs.find(("codex.exe", "codex.cmd") if writers.WINDOWS else ("codex",), folders)


class _Codex(writers.Session):
    """`codex app-server`: JSON-RPC, one message per line. Without a toolbox it only answers `request`."""

    name = CODEX

    def __init__(self, choice: Choice, instructions: str, toolbox, on_step: Callable[[str], None]) -> None:
        super().__init__(on_step)
        self._steps, self._choice, self._toolbox = _Steps(on_step), choice, toolbox
        self._instructions, self._count, self._thread = instructions, 0, ""
        self._text, self._tokens = "", None

    def _run(self) -> contextlib.AbstractContextManager[subprocess.Popen]:
        if not (command := _codex()):
            raise WriterStopped("Codex was not found. Install it, then try again.")
        return writers.run_tree([*command, *CODEX_ARGS], _agent_environment(), CODEX)

    def request(self, method: str, params: dict) -> dict:
        """Send a request and wait for its answer; other messages are dropped."""
        self._count += 1
        writers._post(self._proc, {"id": self._count, "method": method, "params": params})
        for event in writers.events(self._output.lines, CODEX):
            if event.get("id") == self._count and "method" not in event:
                if "error" in event:
                    raise _reported(CODEX, str((event["error"] or {}).get("message")), CODEX_SIGN_IN)
                return event.get("result") or {}
        raise WriterFailed("Codex stopped before it finished. Try again.")

    def _prepare(self) -> None:
        self.request("initialize", {"clientInfo": {"name": "ragpack", "title": "ragpack", "version": "1"}})
        writers._post(self._proc, {"method": "initialized"})
        if not self._toolbox:
            return
        command, *args = self._toolbox.server()
        # Over the pipe and not with -c: on Windows codex can be a script, which would misread quotes in a path.
        server = {"command": command, "args": args, "required": True, "default_tools_approval_mode": "approve",
                  "env_vars": ["RAGPACK_HOME", "RAGPACK_ASSETS"]}
        started = self.request("thread/start", {
            "approvalPolicy": "never", "sandbox": "read-only", "ephemeral": True, "developerInstructions": self._instructions,
            "config": {f"mcp_servers.{SERVER}": server}, **({"model": self._choice.model} if self._choice.model else {})})
        self._thread, self._model = started["thread"]["id"], started.get("model") or self._choice.model or None
        self._check_servers()

    def _check_servers(self) -> None:
        """Wait for ragpack's tools and refuse those of any other server."""
        wanted, deadline = {spec["name"] for spec in self._toolbox.specs()}, time.monotonic() + SERVER_LIMIT
        while time.monotonic() < deadline:
            listed = self.request("mcpServerStatus/list", {"threadId": self._thread, "detail": "toolsAndAuthOnly"})
            offered = {row["name"]: set(row.get("tools") or {}) for row in listed.get("data") or []}
            if any(tools for name, tools in offered.items() if name != SERVER):
                raise _other_tools(CODEX)
            if offered.get(SERVER) == wanted:
                return
            time.sleep(0.2)
        raise _no_tools(CODEX)

    def _message(self, content: str) -> dict:
        self._count += 1
        return {"id": self._count, "method": "turn/start", "params": {
            "threadId": self._thread, "input": [{"type": "text", "text": content}],
            **({"effort": self._choice.effort} if self._choice.effort else {})}}

    def _read(self) -> dict | None:
        self._steps.reset()
        self._text = ""
        for event in writers.events(self._output.lines, CODEX, lambda: bool(self._steps.running)):
            method, params = event.get("method"), event.get("params") or {}
            if "id" in event and method:  # a request for approval or input
                writers._post(self._proc, {"id": event["id"], "error": {"code": -32601, "message": "not supported"}})
            elif "error" in event:
                return {"status": "failed", "error": event["error"]}
            elif method in ("item/started", "item/completed"):
                self._look(params.get("item") or {}, method == "item/started")
            elif method == "item/agentMessage/delta":
                self._steps.text()
            elif method == "thread/tokenUsage/updated":
                total = (params.get("tokenUsage") or {}).get("total")
                self._tokens = _tokens(writers._count(total, "inputTokens"), writers._count(total, "outputTokens"))
            elif method == "turn/completed":
                return params.get("turn") or {}
        return None

    def _look(self, item: dict, started: bool) -> None:
        kind = item.get("type")
        if kind not in CODEX_ITEMS or kind == "mcpToolCall" and item.get("server") != SERVER:
            raise _other_tools(CODEX)
        if kind == "agentMessage" and not started:
            self._text = str(item.get("text") or "")  # the last one is the answer
        elif kind == "mcpToolCall":
            self._steps.tool(item.get("id")) if started else self._steps.running.discard(item.get("id"))

    def _answer(self, result: dict) -> Answer:
        if result.get("status") != "completed":
            error = result.get("error") or {}
            info = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", json.dumps(error.get("codexErrorInfo")))  # "usageLimitExceeded"
            raise _reported(CODEX, f"{info} {error.get('message')}", CODEX_SIGN_IN)
        if not self._text.strip():
            raise WriterFailed("Codex returned an empty answer. Try again.")
        return Answer(self._text.strip(), self._model, self._tokens)


def _codex_models(rows: list) -> list[dict]:
    return [{"id": row["model"], "name": usage._text(row.get("displayName"), 80) or row["model"], "description": "",
             "efforts": [effort for effort in settings.EFFORTS
                         if effort in [level.get("reasoningEffort") for level in row.get("supportedReasoningEfforts") or []]]}
            for row in rows if not row.get("hidden") and settings.MODEL.fullmatch(row["model"])]


def _codex_source() -> dict:
    if not _codex():
        return {"state": "not-found", "hint": "Codex is not installed. ragpack does not support it yet."}
    if os.environ.get(TRY_CODEX) != "1":
        return {"state": "hidden", "hint": "Codex is not released in ragpack yet."}
    with _Codex(Choice(), "", None, lambda step: None) as codex:
        account = codex.request("account/read", {"refreshToken": False})
        if account.get("requiresOpenaiAuth") and not account.get("account"):
            return {"state": "not-configured", "hint": CODEX_SIGN_IN}
        return {"state": "ready", "models": _codex_models(codex.request("model/list", {"limit": 100}).get("data") or [])}


# --- the loop that ragpack runs itself ---

class _Loop:
    """Sends a prompt, runs the tools the model asks for and sends their results, until there is an answer.

    `model.send(content, final, alive)` takes the prompt or [(call id, name, result)] and returns the text and the
    calls [(id, name, arguments)]; `final` asks for an answer without tools."""

    def __init__(self, model, toolbox, on_step: Callable[[str], None]) -> None:
        self._sender, self._toolbox, self._on_step = model, toolbox, on_step
        self._usable = True

    def ask(self, prompt: str) -> Answer:
        if not self._usable:  # the last exchange broke off in the middle
            raise SessionLost(f"{self._sender.name} ended the session.")
        self._usable = False
        steps, deadline = _Steps(self._on_step), time.monotonic() + writers.TOTAL_LIMIT

        def alive(text: bool = False) -> None:
            if time.monotonic() > deadline:
                raise WriterFailed(f"{self._sender.name} took longer than {writers.TOTAL_LIMIT / 60:.0f} minutes. Try again.")
            if text:
                steps.text()

        self._on_step("sent")
        text, calls = self._sender.send(_sendable(prompt), False, alive)
        for done in range(1, ROUNDS + 1):
            if not calls:
                break
            steps.reset()
            results = []
            for call, name, arguments in calls:
                results.append((call, name, self._call(name, arguments, results)))
            alive()
            text, calls = self._sender.send(results, done == ROUNDS, alive)
        if not text.strip():
            raise WriterFailed(f"{self._sender.name} returned an empty answer. Try again.")
        self._usable = True
        return Answer(text.strip(), self._sender.model, self._sender.tokens)

    def _call(self, name: str, arguments: object, results: list) -> str:
        if not isinstance(arguments, dict):
            return "error: the arguments must be an object"
        room = {"room": self._sender.room(results)} if hasattr(self._sender, "room") else {}
        return _sendable(self._toolbox.call(name, arguments, **room))


def _sendable(text: str) -> str:
    """Without half characters, which cannot be sent."""
    return text.encode("utf-8", "replace").decode()


# --- Claude API ---

API = "The Claude API"
API_KEY = "Save a Claude API key in Settings."
API_TOKENS = 32_000  # for one reply, with its thinking


def _api_client(timeout: float, **options):
    try:
        import anthropic
    except ImportError:
        raise WriterStopped("Claude API support is not installed. Run `uv sync --extra claude`, then try again.")
    if not (key := settings.api_key()):
        raise WriterStopped(API_KEY)
    return anthropic.Anthropic(api_key=key, timeout=timeout, **options)


def _api_error(error: Exception) -> RuntimeError:
    """The SDK has already repeated what is worth repeating."""
    status, text = getattr(error, "status_code", None), str(error)
    if status in (401, 403):
        return WriterStopped("The Claude API does not accept the key. Save another one in Settings.")
    if status == 429 or writers.USAGE_LIMIT.search(text):
        return WriterStopped("The limit of the Claude API is reached. Try again later.")
    if status == 404:
        return WriterStopped("The Claude API does not know this model. Choose another model.")
    if status == 413 or writers.TOO_LONG.search(text):
        return WriterFailed("The text is too large for the model.")
    if status is None:
        return WriterFailed("The Claude API could not be reached. Check the network, then try again.")
    return WriterFailed(f"The Claude API reported an error (HTTP {status}). Try again.")


def _api_efforts(model) -> list[str]:
    levels = getattr(getattr(model, "capabilities", None), "effort", None)
    return [effort for effort in settings.EFFORTS if getattr(getattr(levels, effort, None), "supported", False)]


class _ClaudeAPI:
    name = API

    def __init__(self, choice: Choice, instructions: str, toolbox) -> None:
        from ragpack.llm import DEFAULT_MODELS
        self.model, self.tokens = choice.model or DEFAULT_MODELS["claude"], NO_TOKENS
        self._client, self._messages = _api_client(writers.IDLE_LIMIT), []
        try:  # some models refuse a request with an effort
            efforts = _api_efforts(self._client.models.retrieve(self.model))
        except Exception as e:  # noqa: BLE001 - errors of the HTTP library are not all errors of the SDK
            raise _api_error(e)
        self._request = {
            "model": self.model, "max_tokens": API_TOKENS, "system": _sendable(instructions), "tools": toolbox.specs(),
            "cache_control": {"type": "ephemeral"}, "betas": ["server-side-fallback-2026-07-01"], "fallbacks": "default",
            **({"output_config": {"effort": choice.effort}} if choice.effort in efforts else {})}

    def send(self, content: str | list, final: bool, alive: Callable) -> tuple[str, list]:
        if isinstance(content, list):
            content = [{"type": "tool_result", "tool_use_id": call, "content": text, "is_error": text.startswith("error:")}
                       for call, _name, text in content]
        self._messages.append({"role": "user", "content": content})
        # The tools stay in the last request too: the earlier calls refer to them.
        choice = {"tool_choice": {"type": "none"}} if final else {}
        try:
            with self._client.beta.messages.stream(messages=self._messages, **self._request, **choice) as stream:
                for event in stream:
                    alive(event.type == "content_block_start" and event.content_block.type == "text")
                reply = stream.get_final_message()
        except WriterFailed:
            raise
        except Exception as e:  # noqa: BLE001 - as above
            raise _api_error(e)
        return self._take(reply)

    def _take(self, reply) -> tuple[str, list]:
        used = vars(reply.usage)
        cached = {key: used.get(key) or 0 for key in ("cache_read_input_tokens", "cache_creation_input_tokens")}
        self.tokens = _tokens(writers._count({**used, **cached}, "input_tokens", *cached),
                              writers._count(used, "output_tokens"), self.tokens)
        if reply.stop_reason == "refusal":
            raise WriterFailed("The model declined this question.")
        if reply.stop_reason not in ("end_turn", "tool_use", "stop_sequence"):
            raise WriterFailed("The Claude API did not give a complete answer. Try again.")
        self._messages.append({"role": "assistant", "content": reply.content})  # with its thinking, unchanged
        self.model = reply.model
        calls = [(b.id, b.name, b.input) for b in reply.content if b.type == "tool_use"]
        text = "".join(b.text for b in reply.content if b.type == "text")
        return text, calls if reply.stop_reason == "tool_use" else []


def _claude_api_source() -> dict:
    if not settings.load()["api_key_set"]:
        return {"state": "not-configured", "hint": API_KEY}
    try:
        client = _api_client(writers.CHECK_LIMIT, max_retries=0)
    except WriterStopped as e:
        return {"state": "not-configured", "hint": str(e)}
    try:
        models = [{"id": m.id, "name": usage._text(m.display_name, 80) or m.id, "description": "", "efforts": _api_efforts(m)}
                  for m in client.models.list() if settings.MODEL.fullmatch(m.id)]
    except Exception as e:  # noqa: BLE001 - as above
        error = _api_error(e)
        return {"state": "not-configured" if getattr(e, "status_code", None) in (401, 403) else "failed", "hint": str(error)}
    return {"state": "ready", "models": models}


# --- Ollama ---

OLLAMA = "Ollama"
OLLAMA_CHARS = 80_000  # what fits into the largest window of llm.ollama_context; Ollama cuts the rest without an error


def _ollama_host() -> tuple[str, str, bool]:
    """(address, host, whether that is this computer). The address is the user's own setting."""
    url = settings.load()["ollama_url"].rstrip("/")
    try:
        parts = urlsplit(url)
        host = parts.hostname or ""
    except ValueError:
        parts, host = None, ""
    if not host or parts.scheme not in ("http", "https"):
        raise WriterStopped("The address of Ollama in Settings is not valid. It starts with http:// or https://.")
    try:
        local = host == "localhost" or ipaddress.ip_address(host).is_loopback
    except ValueError:
        local = False
    return url, host, local


def _ollama(path: str, body: dict | None = None, timeout: float | None = None):
    """The open response of a request."""
    url, _host, local = _ollama_host()
    # A proxy would carry the text to another computer, although the provider shown is this one.
    opener = urllib.request.build_opener(*([urllib.request.ProxyHandler({})] if local else []))
    request = urllib.request.Request(f"{url}{path}", None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    return opener.open(request, timeout=timeout or writers.CHECK_LIMIT)


def _ollama_error(error: Exception) -> RuntimeError:
    status = getattr(error, "code", None)
    if status == 404:
        return WriterStopped("Ollama does not have this model. Choose another model.")
    if status == 429:
        return WriterStopped("The limit of Ollama is reached. Try again later.")
    if status is not None:
        return WriterFailed(f"Ollama reported an error (HTTP {status}). Try again.")
    if isinstance(error, TimeoutError) or isinstance(getattr(error, "reason", None), TimeoutError):
        return WriterFailed("Ollama did not answer in time. Try again.")
    if isinstance(error, urllib.error.URLError):
        return WriterStopped("Ollama could not be reached. Start Ollama, then try again.")
    return WriterFailed("Ollama stopped before it finished. Try again.")


OLLAMA_ERRORS = (OSError, http.client.HTTPException, ValueError, LookupError, TypeError, AttributeError)


def _usable_model(model: str) -> bool:
    """It can use tools, and it runs where Ollama runs: a cloud model would send the text on to ollama.com."""
    with _ollama("/api/show", {"model": model}) as response:
        shown = json.load(response)
    return "tools" in (shown.get("capabilities") or []) and not shown.get("remote_host")


class _Ollama:
    name = OLLAMA

    def __init__(self, choice: Choice, instructions: str, toolbox) -> None:
        from ragpack.llm import DEFAULT_MODELS
        self.model, self.tokens = choice.model or DEFAULT_MODELS["ollama"], NO_TOKENS
        try:
            usable = _usable_model(self.model)
        except OLLAMA_ERRORS as e:
            raise _ollama_error(e)
        if not usable:
            raise WriterStopped("This Ollama model cannot use tools on its computer. Choose another model.")
        self._messages = [{"role": "system", "content": _sendable(instructions)}]
        self._tools = [{"type": "function", "function": {"name": spec["name"], "description": spec["description"],
                                                         "parameters": spec["input_schema"]}} for spec in toolbox.specs()]

    def _size(self) -> int:
        return len(json.dumps([self._messages, self._tools], ensure_ascii=False))

    def room(self, results: list) -> int:
        """Characters that the next tool result may have, after the results of this round."""
        return OLLAMA_CHARS - self._size() - sum(len(json.dumps(text, ensure_ascii=False)) for *_, text in results)

    def send(self, content: str | list, final: bool, alive: Callable) -> tuple[str, list]:
        from ragpack.llm import ollama_context
        if isinstance(content, str):
            self._messages.append({"role": "user", "content": content})
            if self._size() > OLLAMA_CHARS:
                raise WriterFailed("The text is too large for Ollama. Ask a shorter question or start a new chat.")
        else:
            self._messages += [{"role": "tool", "tool_name": name, "content": text} for _call, name, text in content]
        body = {"model": self.model, "messages": self._messages, "stream": True,
                "options": {"num_ctx": ollama_context(" " * self._size())}, **({} if final else {"tools": self._tools})}
        try:
            return self._receive(body, alive)
        except OLLAMA_ERRORS as e:
            raise _ollama_error(e)

    def _receive(self, body: dict, alive: Callable) -> tuple[str, list]:
        text, calls, last = "", [], {}
        with _ollama("/api/chat", body, writers.TOTAL_LIMIT) as response:  # silent while it loads the model
            for line in response:
                last = json.loads(line)
                if "error" in last:
                    raise WriterFailed("Ollama reported an error. Try again.")
                message = last.get("message") or {}
                text += message.get("content") or ""
                calls += message.get("tool_calls") or []
                alive(bool(message.get("content")))
        if not last.get("done") or last.get("done_reason") == "length":
            raise WriterFailed("Ollama did not give a complete answer. Try again.")
        self.tokens = _tokens(writers._count(last, "prompt_eval_count"), writers._count(last, "eval_count"), self.tokens)
        self._messages.append({"role": "assistant", "content": text, **({"tool_calls": calls} if calls else {})})
        return text, [("", call["function"]["name"], call["function"].get("arguments")) for call in calls]


def _ollama_source() -> dict:
    try:
        with _ollama("/api/tags") as response:
            names = [str(row["name"]) for row in json.load(response)["models"]]
        with ThreadPoolExecutor(8) as pool:
            usable = list(pool.map(_usable_model, names))
    except WriterStopped as e:
        return {"state": "not-configured", "hint": str(e)}
    except OLLAMA_ERRORS as e:
        error = _ollama_error(e)
        return {"state": "not-found" if isinstance(error, WriterStopped) else "failed", "hint": str(error)}
    models = [{"id": name, "name": name, "description": "", "efforts": []}
              for name, ok in zip(names, usable, strict=True) if ok and settings.MODEL.fullmatch(name)]
    if not models:
        return {"state": "not-configured", "hint": "Ollama has no model that can use tools. Get one, then try again."}
    return {"state": "ready", "models": models, "note": "Not tried with a real model yet"}


def _ollama_provider() -> str:
    try:
        _url, host, local = _ollama_host()
    except WriterStopped:
        return OLLAMA
    return "this computer" if local else usage._text(host, 100)


# --- all sources ---

CHECKS = {  # name, provider, check
    "claude-code": ("Claude Code", "Anthropic", _claude_code_source),
    "antigravity": (AGY, "Google", _antigravity_source),
    "codex": (CODEX, "OpenAI", _codex_source),
    "claude-api": ("Claude API", "Anthropic", _claude_api_source),
    "ollama": (OLLAMA, "", _ollama_source),
}
SOURCES = tuple(CHECKS)


def provider(source_id: str) -> str:
    """Who receives the text that is sent to a source."""
    return CHECKS[source_id][1] or _ollama_provider()


def _source(source_id: str) -> dict:
    name, _, check = CHECKS[source_id]
    try:
        found = check()
    except Exception as e:  # noqa: BLE001 - one broken source must not hide the others
        known = isinstance(e, (WriterStopped, WriterFailed))
        found = {"state": "failed", "hint": str(e) if known else f"The check of {name} could not run. Try again."}
    return {"id": source_id, "name": name, "provider": provider(source_id), "hint": "", "note": "",
            "profiles": [], "models": [], **found}


def sources(on_source: Callable[[dict], None] | None = None, only: str | None = None) -> list[dict]:
    """Check all sources, or one, at the same time and list their models. No prompt is sent.

    on_source gets each result as it arrives, on the calling thread."""
    if only:
        _known(only)
    ids = (only,) if only else SOURCES
    writers._handle_terminate()  # only possible on this thread
    results = {}
    with ThreadPoolExecutor(len(ids)) as pool:
        for future in as_completed([pool.submit(_source, source_id) for source_id in ids]):
            result = future.result()
            results[result["id"]] = result
            if on_source:
                on_source(result)
    return [results[source_id] for source_id in ids]


def _known(source_id: str) -> None:
    if source_id not in SOURCES:
        raise ValueError(f"unknown source {source_id!r}; use one of {', '.join(SOURCES)}")


def _open(source_id: str, choice: Choice, instructions: str, toolbox, on_step: Callable[[str], None]):
    programs = {"claude-code": _ClaudeCode, "antigravity": _Antigravity, "codex": _Codex}
    if source_id in programs:
        return programs[source_id](choice, instructions, toolbox, on_step)
    model = {"claude-api": _ClaudeAPI, "ollama": _Ollama}[source_id](choice, instructions, toolbox)
    return contextlib.nullcontext(_Loop(model, toolbox, on_step))


@contextlib.contextmanager
def session(source_id: str, choice: Choice, instructions: str, toolbox,
            on_step: Callable[[str], None] | None = None) -> Iterator:
    """An object whose ask(prompt) gives a writers.Answer; a second ask corrects the first answer.

    on_step gets "sent", and "writing" each time text starts. The effort of the choice has to be one that sources()
    lists for the model, or "" when it lists none."""
    _known(source_id)
    if choice.model and not settings.MODEL.fullmatch(choice.model) or choice.effort not in ("", *settings.EFFORTS):
        raise ValueError("unknown form of model or effort")
    if choice.profile and source_id != "claude-code":
        raise ValueError("only Claude Code has profiles")
    if source_id == "codex" and os.environ.get(TRY_CODEX) != "1":
        raise WriterStopped("Codex is not released in ragpack yet. Choose another source.")
    with contextlib.ExitStack() as stack:
        try:
            opened = stack.enter_context(_open(source_id, choice, instructions, toolbox, on_step or (lambda step: None)))
        except OSError:  # its text holds a local path
            raise WriterFailed(f"{CHECKS[source_id][0]} could not be started: a temporary file could not be written.")
        yield opened
