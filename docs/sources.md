# Sources of models for the chat

`ragpack sources` checks which models on this computer can answer questions. The check sends no prompt.

| Source | What it needs | Who receives the text | Efforts |
|---|---|---|---|
| Claude Code | The program, signed in; any of its profiles | Anthropic | Per model |
| Antigravity | The program, signed in; its current account only | Google | Per model |
| Codex | Hidden: not tried with the real program yet | OpenAI | Per model |
| Claude API | An API key in Settings and `uv sync --extra claude` | Anthropic | Per model |
| Ollama | Ollama running, with a model that can use tools | The computer in the Ollama address of Settings | None |

A source is `ready`, `not-found`, `not-configured`, `failed` (it did not answer as expected) or `hidden`. Only a `ready` one can be used.

## What is sent

The question, the earlier turns that belong to it, ragpack's instructions, and what the model reads with ragpack's tools. All of it is redacted first. For Ollama the provider is shown as "this computer" only when its address is a loopback address; a proxy is not used then. Cloud models of Ollama are not listed, because they pass the text on.

## What a model can do

It gets ragpack's read-only tools for one pack and nothing else: no shell, files, web or other server.

- **Claude Code** starts without its own tools and settings. ragpack waits until its tool server is connected and stops the program when any other tool is offered.
- **Antigravity** runs with an agent file in a temporary folder. Its internal tool `manage_task` stays. Your own Antigravity servers start too, but cannot be used. ragpack stops the program when it uses any other tool.
- **Claude API** and **Ollama**: ragpack runs the tools itself, at most 8 rounds for one prompt. Then the model has to answer.

Programs run in a temporary folder that is removed afterwards, and end together with ragpack. Variables of the environment that hold another account or key are not passed on, except to Claude Code with its default account.

## Limits

- A source that sends nothing for 2 minutes, or 5 minutes while a tool runs, is stopped; one prompt takes at most 10 minutes.
- Antigravity takes at most 150,000 bytes in one prompt. It cuts longer ones without an error, so ragpack refuses them.
- Antigravity keeps every conversation on this computer. ragpack removes its own after each question; one stays when ragpack is ended in the middle of a question.
- Ollama gets a window of at most 32,768 tokens. Results that do not fit are left out, and the model is told so.
- Codex can be tried with the environment variable `RAGPACK_TRY_CODEX=1`.
