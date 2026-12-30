# Desktop app

The ragpack app (Windows first) is a thin Tauri window over the same `ragpack` command line tool; every action runs a sidecar command with `--json` ([contract](../specs/002-desktop-installer/contracts/sidecar-cli.md)). A scan from the app and from the terminal produce the same pack.

When the app starts it checks ragpack and the AI agents, without sending a prompt, and opens after at most 5 seconds. A warning appears only for the default agent; its error log is on the AI Agents screen.

## Screens

| Screen | What you do |
|---|---|
| Repositories | See every scanned repository with status (Up to date, Changed, Missing), last scan and profile; Open, Rescan, Remove, Locate. Locate gives the pack, with its documents, to the new folder of a moved repository; a folder without the scanned commit, or one that already has a pack, is refused (`ragpack repos --move OLD NEW`). Remove asks whether to keep or delete the data. Refreshes every 30 seconds. |
| New scan | Pick a folder, a scan profile (limits and time budget shown) and who writes the documents: agent, account profile, model, effort and the documents. Then press Start scan once. Follow the percentage and the process log, cancel, read the result and open its folder. |
| Pack | Tabs for Documents (Markdown with Mermaid diagrams; inferred statements marked; citations and links to scanned files open the file in VS Code, or its folder when VS Code is not installed, web links open in the browser, any other link does nothing, and raw HTML is shown as text), Folder tree, Findings (grouped by file), Evaluation, and People: who knows which module, and the handover of a person you pick ([people.md](people.md)). **Write documents (n)** asks who writes, then writes what is unwritten or stale. **Rewrite** writes one document again; its current text stays until the new one passed its checks. **Save a copy** saves the pack elsewhere. |
| Chat | Ask questions about a scanned repository. Choose the source, the model and the effort; every claim of an answer opens its file ([chat.md](chat.md)). |
| AI Agents | Save the default agent and its account profile, model and effort; see the error log of a failed check. Optional: connect or disconnect ragpack for Claude Code, Claude Desktop, Codex and Antigravity. |
| Settings | Optional own model (Claude API key or local Ollama), tokens to read review comments, storage, and theme (kept by the app itself, not in `settings.json`). |

## Connecting agents

Connecting lets an agent search and update packs while you work with it. It is not needed to get the documents written.

Connect edits only the `ragpack` entry of the client's configuration and keeps a `<file>.ragpack-backup` copy first. A file that cannot be parsed is left untouched and the error is shown. Restart the client afterwards.

| Client | Configuration file |
|---|---|
| Claude Code | `%USERPROFILE%\.claude.json` (`mcpServers.ragpack`) |
| Claude Desktop | `%APPDATA%\Claude\claude_desktop_config.json` (`mcpServers.ragpack`) |
| Codex | `%USERPROFILE%\.codex\config.toml` (`[mcp_servers.ragpack]`) |
| Antigravity | `%USERPROFILE%\.gemini\config\mcp_config.json` (`mcpServers.ragpack`) |

The same works from a terminal: `ragpack clients`, `ragpack connect codex`, `ragpack disconnect codex`.

## Who writes the documents

A scan finds files, symbols and findings by itself. Explanations need an AI, and you choose which one on New scan:

| Writer | Needs | Where redacted code goes |
|---|---|---|
| Claude Code | Claude Code installed and signed in | its provider; uses your plan |
| Own model | Claude API key or Ollama, set in Settings | the Claude API, or your Ollama server |
| Scan only | nothing | nowhere |

- No AI is used until you choose one. The AI Agents screen saves the defaults; every start shows them, and a change there is for that run only.
- Claude Code does not need a connection to your AI chat, and its configuration is not changed. It runs without any tools: ragpack sends the code and saves the answer.
- Up to three documents are written at a time. A large document can take a few minutes. The run goes on when you open another screen of the app; closing the app stops it.
- **Cancel** stops the writer and keeps finished documents. **Write documents** on the pack continues with the rest.
- When Claude Code is signed out or its usage limit is reached, the run stops and the remaining documents are listed as skipped. One failed document does not stop the others. A writer problem never fails the scan.

### Account profile, model and effort

- **Account profile**: a Claude Code folder with one account, such as `.claude` or `.claude-work`. ragpack finds those in your home folder and accepts any other folder. It only tests whether the sign-in file exists and never reads it. With a chosen profile, API keys and cloud settings in the environment are not used. "Default account" leaves the environment as it is.
- **Model and effort**: as listed by Claude Code, or a typed model name. Without saved defaults: the default model and effort `low`.
- **Light model**: a second, cheaper model for the module documents. The chosen model writes everything else. Without one, one model writes all.
- **Remaining usage** is read from Claude Code without a model request, when you select a profile or press Refresh. It says "Unknown" when Claude Code does not report it; older versions cannot. It never blocks a start.
- **Documents**: tick what you need. Pages for tests, docs, specs and hidden folders are off at first. The input tokens shown are an estimate; the result shows the tokens used.

From a terminal:

```sh
ragpack writers                                   # who is ready, and what is missing
ragpack scan <repo> --writer claude-code
ragpack generate <repo or pack> --writer claude-code   # write what is unwritten or stale
ragpack scan <repo> --writer none                 # scan only
ragpack settings set writer claude-code           # default for later runs
ragpack agents                                    # account profiles and saved defaults
ragpack agents set claude-code --model sonnet --effort medium
ragpack usage claude-code --profile <folder>      # remaining usage and models
ragpack health                                    # check the agents
ragpack documents <repo or pack>                  # documents with their estimated tokens
ragpack generate <repo or pack> --agent-model opus --effort high --docs overview,modules/api
```

`--agent-profile`, `--agent-model`, `--effort` and `--light-model` (for module documents) are for one run. `--docs` takes `default` (as in the app), `all` or a list of ids.

With no writer saved, `ragpack scan` uses the own model when Settings names one. `ragpack eval` always uses the own model.

## Findings

Findings are grouped by file, the most severe first. A secret finding is a suspicion to check: its value is hidden in the app and from AI. Findings in test files are marked; those of the general rules count as Low there. What is reported and what is not: [security.md](security.md).

## Where the data is

Packs are stored in the data folder, not in the repository. The scan result, the pack and Settings show the path, with **Copy path** and **Open folder**.

- **Save a copy** makes a new folder where you choose. *Documents only* holds the Markdown files and a start page. *Everything* also holds the search data and findings, and `ragpack query <copy> "..."` works on it. A copy does not contain the location of the repository on your computer.
- **Remove** on Repositories either takes the repository off the list and keeps the data, or deletes the data. The repository itself is never changed.
- A deletion is reported only when the data is gone. When another program uses the folder, nothing is deleted and the app says so.
- **Storage** in Settings lists packs that are no longer on the list, and entries whose data is missing.
- A pack that is being scanned or written cannot be copied or deleted.

From a terminal:

```sh
ragpack storage                             # data folder, packs and sizes
ragpack open-folder <repo or pack>
ragpack copy <repo or pack> <folder>        # add --docs-only for the documents
ragpack delete <repo or pack>               # asks first; --yes in scripts, --with-chats also for chats and people
```

Agents connected through MCP cannot delete packs.

## Secrets

The Claude API key and the tokens for GitHub and Bitbucket are stored in Windows Credential Manager (service `ragpack`). `settings.json` only records that they are set; the app shows the last four characters of the key.

## Keyboard and accessibility

Every action works with the keyboard: Tab moves in visual order, Enter or Space activates, Escape closes dialogs. Focus is always visible and moves to the screen title after navigation. Status messages are announced to screen readers; colors always come with text and an icon. The theme follows the system unless set in Settings; animations stop when the system asks for reduced motion.
