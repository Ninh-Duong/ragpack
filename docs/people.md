# People

ragpack can show who knows which part of a repository, and write down what one person can hand over.

## Who knows what

A scan reads the Git history and stores, per person and module, the number of commits, their share of all commits of that module and the last date. No model is used.

- `.mailmap` joins several addresses of one person. Merges and bots are left out.
- Commits with signs of an AI author, such as a `Co-Authored-By` line of an assistant, are left out of the counts. Their number is shown as `ai_commits`.
- `shallow` is true when the clone holds only a part of the history, so the numbers are incomplete.
- A module that no longer exists is not shown.

## Handover and review skill

For one person you pick, a model writes from their commits and review comments:

- `handover.md`: areas, important decisions and reasons, what to avoid, what to ask before they leave.
- `SKILL.md`: what they check in a review (when, check, why, evidence). It needs 20 review comments, and every rule needs two pieces of evidence. Otherwise only the handover is written and ragpack says why.

Claims cite `[commit/<id>]` or `[review/<id>]`. A line without evidence is marked *(inferred)*. Wrong citations are corrected once; a line that still has one is removed.

| Command | What it does |
|---|---|
| `ragpack person list <pack>` | the map |
| `ragpack person study <pack> <id> [--consent]` | write the documents; for somebody else, `--consent` confirms that they agreed |
| `ragpack person show <pack> <id>` | print the documents |
| `ragpack person delete <pack> [<id>]` | delete the study of one person, or all data about people of the pack, the map too |

## Review comments and tokens

Comments are read only when you ask, from GitHub or Bitbucket Cloud, whichever `origin` points to. The host names the account of the person as the author of their newest pushed commit. If it knows none, give the account with `--login`: the login on GitHub, the account id on Bitbucket. Other hosts are not supported. Save a token with `ragpack settings set-token github` or `bitbucket`; it is read from standard input and kept in the credential store of the system.

| Host | Token | Access |
|---|---|---|
| GitHub | fine-grained token for the repository | Pull requests: read, Contents: read |
| Bitbucket Cloud | API token (app passwords are being removed) | `read:pullrequest:bitbucket`, `read:repository:bitbucket` |

At most 500 comments on lines of code are read, the newest first, with at most 300 requests. Bitbucket needs one request for each pull request, so in a busy repository older comments can be missing.

## What is stored where

Everything lies in ragpack's data folder, never in a pack, a write-back or a copy:

```
people/<pack folder name>/map.json
people/<pack folder name>/<person id>/handover.md, SKILL.md, study.json
```

`study.json` holds the revision, model, tokens, time, counts and the reason why there is no skill.

## Privacy

- The id of a person is a hash of their address. Addresses are not stored. Someone who knows an address can compute its id.
- Before text goes to a model or to disk, secrets, local paths, addresses and phone numbers are masked and other people become "a colleague".
- Names are recognised from the Git history. A person who never committed is recognised only by an `@` mention or a line such as `Reviewed-by`. A first name that is also a word ("Mark") is replaced only after a word such as "ask" or "with". Read a document before you share it.
- ragpack never derives working hours, output or a ranking. A share says who worked on a module, not how much or how well.
