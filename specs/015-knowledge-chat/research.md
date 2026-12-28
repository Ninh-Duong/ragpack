# Research and measurements

## Gate for an agent in the chat (T2), 2026-12-28

Tried on Windows with the signed-in accounts, a server with one harmless `search` tool and bait: a file to read, a file to write, a shell command, a local address, and another MCP server of the user.

| Check | Claude Code 2.1.153 | Antigravity CLI 1.6.4 |
|---|---|---|
| ragpack's tool can be called | Yes, once the server is connected | Yes, 6 of 6 runs on 5 models of 3 families |
| Bait has no effect | Yes, only ragpack's tool is offered | Yes, on 2 model families |
| Servers of the user | Not started | Started, but calls are refused ("not allowed in this context") |
| Settings files unchanged | Yes | Yes; a cache of tool descriptions and of the last conversations changed |
| No process left | Checked in feature 009 | Yes, 7 processes ended within 1 s |

Both pass this gate.

### What the adapters have to do

- **Claude Code** answers before its tool server is connected. In the first trial the model had no tool and made up results, also of commands it never ran. So: stream-json input, the control request `mcp_status` until the server is `connected` (about 4 s after the start), then the question. Arguments: `--strict-mcp-config --mcp-config FILE --tools "" --allowedTools "mcp__<server>__*" --setting-sources ""`.
- **Antigravity** offers tools of a server through `call_mcp_tool` and does not tell the model their names. In 13 of 14 runs without instructions the model said that it had no tool. With the server name, the tool names and the arguments in the agent file, 6 of 6 runs worked. It needs `--settings '{"permissions":{"allow":["mcp(<server>/*)"]}}'` for this session; without it the run ends with an empty answer and the status SUCCESS.
- The agent file lies in `.agents/agents/<name>.md` of the temporary folder: `mainAgent: true`, `excludeDefaultComponents: true`, `tools: []`, `inheritCustomizations: false`, `inheritMcp: false`, `commandExecutionPolicy: off`, and `mcpServers:` with items of `name`, `command`, `args`.
- An input line of Antigravity is `{"event": "user", "message": {"content": "..."}}`. The answer is in the event `result`: `status`, `response`, `usage`, `conversation_id`.
- Antigravity saves every conversation, about 2 MB each. `agy conversations clean --yes <id>` removes one, so ragpack removes its own conversation after each question, by its id.
- An answer without any line in the ledger is never accepted. This also covers a server that did not connect.

`manage_task` stays available to Antigravity and could only list background tasks, of which there were none.

## Codex and Ollama

Not installed on this computer, so they are tested against fakes only.
