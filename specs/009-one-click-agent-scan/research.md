# Research: One-click scan with an AI agent

Trials on 2026-12-25 with Claude Code 2.1.153 on Windows 11, started unattended by a script. The packs were scratch copies.

## How the agent writes

| Way | Result |
|---|---|
| Agent with ragpack's MCP tools, default start | Exit code 0 and "success" in 58 s, but **nothing was saved**: the agent began before the MCP server had connected |
| Same, with `alwaysLoad` on the server | No result within 100 s |
| Same, with `MCP_CONNECTION_NONBLOCKING=0` and `ENABLE_TOOL_SEARCH=false` | Document saved in 49 s (one run) |
| **No tools: prompt on stdin, text back, ragpack saves** | Document saved in 15 s |

**Decision**: no tools. It does not depend on server start-up timing, gives the agent no way to act on the machine, and reuses the existing writing loop. The cost is that the agent sees only the files ragpack selects.

## Large module (`scripts` of a real repository, 23 files)

| Prompt | Effort | Time per answer | Result |
|---|---|---|---|
| 59,000 characters | default | 187 s | Accepted, 46 statements without a citation |
| 247,000 characters | default | 125 s and 144 s | Rejected twice; the final error was a Mermaid label read as a citation |
| 247,000 characters | low | 109 s | Accepted, 3 statements without a citation |
| 247,000 characters | default, earlier run | over 250 s | Stopped by the trial's own limit; cause not known |

Each row is one trial, so the times are indications. Claude Code reported 0.26 to 0.49 USD per first answer at list prices; with a Claude plan this counts against the plan's allowance.

**Decisions**: large prompt, low effort, limits based on activity instead of a short fixed timeout, and a fix for Mermaid labels.

## Signed out

`claude auth status` answers in about 1 s and exits 1 when signed out. Starting a write while signed out ends in 6 s with "Not logged in".

## Cancel

A process in a Windows job object with kill-on-close ended together with its own child within 2 s of its parent being killed. This was first tested with stand-in processes. With the built `ragpack.exe` and three real `claude` processes writing, all of them had ended 1.7 s after ragpack was killed.

## Not tested yet

- Reaching the usage limit during a run: how the message looks in the event stream.
- A complete run over a large repository. Three at a time was used on a sample repository (4 of 4 documents written, 21 s for scan and writing).
- macOS and Linux.
