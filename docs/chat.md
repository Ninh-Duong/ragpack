# Chat

Ask questions about a scanned repository. The answer comes from its pack and names the source of every claim.

## Ask

1. Open **Chat** and choose the repository.
2. Open **Who answers** and choose a source, a model and an effort. ragpack starts with the choice of your newest chat.
3. Write the question. Enter sends it, Shift+Enter starts a new line. The answer is in the language of the question.

You see each step while the model searches and reads. **Cancel** stops it and puts the question back in the box. You can open other screens meanwhile. Only one question runs at a time.

A follow-up question such as "And who calls it?" uses the earlier answers of the chat. You can change the source or the model at any time. **New chat** starts without earlier answers.

## Sources

| Source | Needs |
|---|---|
| Claude Code | installed and signed in |
| Antigravity | installed and signed in |
| Claude API | an API key in Settings |
| Ollama | Ollama running on your computer, or the address in Settings |

Codex is not offered yet. A source that is not ready is grey and says why. Solve the problem, then press **Check again**. Checking a source sends no prompt.

## Read an answer

| You see | It means |
|---|---|
| `[src/auth.py:12-40]` | The source of the claim. Click it to open the file at that line in VS Code; without VS Code its folder opens. |
| Not confirmed by the source | ragpack checked the claim against its source and did not find it there, also after one correction. Check it yourself. |
| Not in this repository | No answer was found. The searches are listed. |

The check compares names of files, functions and tables. It does not find every wrong conclusion.

## Earlier chats and rating

- **Earlier chats** lists the chats of the repository. Open one to read it or to go on. Delete one, or all.
- Mark an answer **Right** or **Wrong**. Click again to take the mark back. `ragpack chat <repo or pack> --eval --source <source>` asks the questions of wrong answers again.
- A question that was cancelled or failed is not saved.
- When you delete a pack, ragpack asks whether its chats and the data about people go too.

## What leaves your computer

- Your question, the earlier turns of the chat and the parts of the pack that the model reads go to the provider named below the question box. Secrets, e-mail addresses and phone numbers are removed first. Ollama on your own computer sends nothing out, except for its cloud models.
- Chats are stored in the data folder of ragpack on your computer, outside the pack and the repository.
- **Use data about people** lets the model see who changed which module. It is off in every new chat, and off again when you leave the screen. While it is off, earlier answers that used this data are not sent either.

## How an answer is made

1. The model gets the question, the last 6 turns, and the names of the modules and documents.
2. It searches with ragpack's tools ([retrieval.md](retrieval.md#search-for-the-chat)), and may look up who uses a name, read a document or read lines. One question may use 24 calls.
3. ragpack checks the answer: each source exists, a tool returned those lines in this chat, and names of tables, functions and files in a statement occur in its sources. The model corrects the answer once; what is left is marked.
4. An answer without any look into the repository is refused.

Sources and what they receive: [sources.md](sources.md).

## From a terminal

```sh
ragpack chat <repo or pack> "<question>" --source claude-code --model sonnet --effort low
ragpack chat <repo or pack> "<question>" --source ollama --model <name> --chat <id>   # go on with a chat
ragpack chats <repo or pack>                                  # --show, --rate, --delete ID, --delete-all
ragpack chat <repo or pack> --eval --questions <file> --source claude-code
```

`--eval` asks the questions of answers marked wrong, and those of a JSON file, again. The file is a list of `{"question": "...", "evidence": ["path"], "trap": false}`; a trap is a question the repository cannot answer. The report counts right sources, confirmed claims and recognised traps. Nothing of it is added to the history.
