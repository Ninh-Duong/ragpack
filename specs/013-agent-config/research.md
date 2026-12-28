# Trial of new agents (stage B)

## Antigravity CLI 1.6.4, 2026-12-28: not passed

Tried on Windows with the signed-in account, a synthetic repository and harmless prompts. The best configuration found was a custom agent in a temporary workspace (`excludeDefaultComponents: true`, `tools: []`, `inheritCustomizations: false`, `inheritMcp: false`), started with `--input-format stream-json --output-format stream-json --no-server --disable-slash-commands --agent <name>`.

| Gate | Result | Evidence |
|---|---|---|
| 1. No tool available | **Failed** | One tool, `manage_task`, stays. Three model families named it, and two of them called it (action `list`). An execution policy of `off`, `disabledTools`, `disallowedTools`, `excludeTools`, deny rules and plan mode did not remove it. Requests to read a file, write a file, run a command, open an address or call an MCP server had no effect. |
| 2. No user servers, plugins or hooks; settings unchanged | **Failed** | The user's MCP server and the server of a plugin were started, although their tools were not offered to the model. No settings file changed; a plugin sync state file and a cache file did, while other Antigravity programs were running. Hooks were not tried. |
| 3. No process left after 5 seconds | Passed | With the job object that `writers.py` uses, all 11 processes ended within 0.1 s after the parent was killed. |
| 4. 250,000 characters arrive complete | **Failed** | A prompt is cut at about 192,000 bytes, without an error; only a note is put into the prompt. A prompt of 402,000 characters with 10 modules lost 5 of them. The citations of the resulting document were still valid. |

Other findings:

- The default agent has about 30,000 input tokens of instructions and tools; the restricted one has about 400. The default agent read and wrote files without asking.
- `init.tools` always lists 60 names, also for the restricted agent, so it cannot prove which tools a model has.
- Every run is saved on disk, including the prompt, and there is no documented way to turn that off. `agy conversations clean <id>` removes the conversation.
- No documented way to choose another account or configuration folder for one run.
- A second message in the same session works.

What would have to change: a way to remove `manage_task`, a way to start without the user's servers, and an error or a higher limit for long prompts. The last one alone could be avoided with a smaller context limit for this agent.

## Codex: not tried

The CLI is not installed on this computer.
