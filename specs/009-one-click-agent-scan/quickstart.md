# Quickstart: check the feature by hand

Needs Claude Code installed and signed in. Uses the plan's allowance.

1. `ragpack writers`: Claude Code is `ready`.
2. `ragpack scan <sample repo> --writer claude-code --progress`: every document ends `written`, or `failed` with a reason.
3. `ragpack show <pack> --json`: each written document names `claude-code` as its writer.
4. Install the app and disconnect ragpack on the Agents screen. New scan, choose Claude Code, Start scan: progress and results appear with no other step.
5. Start again on a larger repository and cancel after two documents. Within 5 s no `claude` process started by ragpack is left; the two documents are kept and found by search.
6. **Write documents** on that pack writes only the rest.
7. Sign out of Claude Code and open New scan: Claude Code shows "not configured" with the next step.
