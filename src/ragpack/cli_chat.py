"""Commands of the chat and of the data about people; registered by cli.parser()."""

import json
import sys
from pathlib import Path

from ragpack.cli import _agent_choice, _choose_writer, _emit, _model_args, _not_ready, _print
from ragpack.paths import resolve_pack

HOSTS = ("github", "bitbucket")


# ---------- chat ----------

def cmd_sources(args):
    from ragpack import agents
    found = agents.sources((lambda s: _emit({"event": "source", **s})) if args.progress else None, args.only)
    if args.progress:
        _emit({"sources": found})
        return
    _print(args, {"sources": found}, "\n".join(f"{s['id']:<12} {s['state']:<15} {s['hint'] or len(s['models'])}"
                                              + ("" if s["hint"] else " models") for s in found))


def _choice(args):
    """The model of a question. Without --effort a source uses its own default."""
    from ragpack.writers import Choice
    return Choice(profile=args.profile or "", model=args.model or "", effort=args.effort or "")


def _asked(args) -> str:
    """The question of the command, else one JSON line from stdin: a long command line fails on Windows."""
    if args.question is not None:
        return args.question
    try:
        return str(json.loads(sys.stdin.readline())["question"])
    except (ValueError, KeyError, TypeError):
        raise ValueError('no question; give it as an argument or as {"question": "..."} on stdin')


def _evaluation_text(r: dict) -> str:
    row = lambda key: "{} of {}".format(*r[key])  # noqa: E731
    return (f"Questions: {r['questions']}, failed: {r['failed']}\nRight source cited: {row('source_found')}\n"
            f"Claims confirmed: {row('claims_confirmed')}\nTraps recognised: {row('traps_recognised')}\n"
            f"Tokens: {r['tokens']['input']:,} input, {r['tokens']['output']:,} output")


def cmd_chat(args):
    from ragpack import chat
    from ragpack.writers import WriterFailed, WriterStopped
    pack = resolve_pack(args.pack)
    try:
        if args.eval:
            r = chat.evaluate(pack, args.source, _choice(args), args.questions)
            _print(args, r, _evaluation_text(r))
            return
        turn = chat.answer(pack, _asked(args), _choice(args), args.source, args.chat, args.people, _emit if args.json else None)
    except (WriterStopped, WriterFailed) as e:
        raise ValueError(str(e))  # its text is written for the user
    if args.json:
        _emit({"event": "answer", **turn})
        return
    problems = "".join(f"\nNot confirmed: {p['claim']} ({p['reason']})" for p in turn["problems"])
    print(f"{turn['text']}\n{problems}\nChat {turn['chat_id']}, answered by {turn['provider']}")


def cmd_chats(args):
    from ragpack import chat
    pack = resolve_pack(args.pack)
    if args.show:
        _print(args, chat.load(pack, args.show))
        return
    if args.rate:
        chat_id, turn, rating = args.rate
        chat.rate(pack, chat_id, int(turn), None if rating == "none" else rating)
    elif args.delete or args.delete_all:
        chat.delete(pack, args.delete)
    else:
        rows = chat.chats(pack)
        _print(args, rows, "\n".join(f"{c['id']}  {c['updated_at']}  {c['turns']:>3}  {c['title']}" for c in rows) or "No chats.")
        return
    _print(args, {"ok": True}, "Done.")


# ---------- people ----------

def _repo(pack: Path) -> Path | None:
    from ragpack.pack import repo_root
    try:
        return repo_root(pack)
    except FileNotFoundError:
        return None


def save_people(repo: Path, pack: Path) -> str | None:
    """Store who changed what after a scan. A problem here never fails the scan; its reason is returned."""
    from ragpack import llm, people
    from ragpack.pack import load_json
    try:
        people.save(pack, people.scan(repo, load_json(pack, "codemap.json")))
    except Exception as e:  # noqa: BLE001 - the pack is complete without it
        return llm.reason(e)
    return None


def _person_list(args, pack: Path) -> None:
    from ragpack import people, reviews
    repo, found = _repo(pack), people.load(pack) or {"people": []}
    for p in found["people"]:
        p.update(studied=people.info(pack, p["id"]) is not None, tokens=people.estimate(p),
                 you=bool(repo) and people.is_you(repo, p["id"]))
    _print(args, {**found, "host": reviews.host(repo) if repo else None}, "\n".join(
        f"{p['id']}  {p['name']}: " + ", ".join(m["name"] for m in p["modules"][:3]) for p in found["people"])
        or "Nothing is known yet; scan the repository again.")


def _comments(repo: Path, person_id: str, login: str | None) -> list[dict] | None:
    """Review comments of a person; None without a token, a supported host or an account of theirs there."""
    from ragpack import people, reviews, settings
    host = reviews.host(repo)
    token = settings.token(host["kind"]) if host else None
    if not token:
        return None
    login = login or reviews.author(host, people.newest_commit(repo, person_id), token)
    return reviews.comments(host, login, token) if login else None


def _person_study(args, pack: Path) -> None:
    from ragpack import llm, people, writers
    repo = _repo(pack)
    if repo is None:
        raise ValueError("the repository of this pack is not there any more")
    if not args.consent and not people.is_you(repo, args.person):
        raise ValueError("this is another person; confirm with --consent that they agreed")
    writer, _ = _choose_writer(args, "own-model")
    if writer == "none":
        raise ValueError("no writer chosen; use --writer claude-code or --writer own-model")
    choice = _agent_choice(args, writer)
    if problem := _not_ready(writer, choice):
        raise ValueError(problem)
    comments = _comments(repo, args.person, args.login)
    step = lambda kind: _emit({"event": "step", "kind": kind}) if args.json else None  # noqa: E731
    if writer == "own-model":
        provider, model, kw = _model_args(args)
        r = people.study(pack, args.person, lambda p: writers.Answer(llm.complete(p, provider, model, **kw), model, None),
                         comments, step)
    else:
        with writers.ClaudeCode(choice) as agent:
            r = people.study(pack, args.person, agent.ask, comments, step)
    r = {**r, "skill": bool(r["skill"])}
    _emit(r) if args.json else print(f"{r['handover']}\n{r['reason']}")


def cmd_person(args):
    from ragpack import people
    pack = resolve_pack(args.pack)
    if args.action == "list":
        return _person_list(args, pack)
    if args.action == "delete":
        people.delete(pack, args.person)
        return _print(args, {"ok": True}, "Deleted.")
    if not args.person:
        raise ValueError("name the person by the id that `ragpack person list` shows")
    if args.action == "study":
        return _person_study(args, pack)
    shown = people.show(pack, args.person)
    if shown["handover"] is None:
        raise ValueError("nothing was written about this person")
    _print(args, {**shown, "reason": (people.info(pack, args.person) or {}).get("reason", "")},
           "\n\n".join(filter(None, shown.values())))


# ---------- parser ----------

def register(add, writer_flags) -> None:
    so = add("sources", help="the sources of models for the chat and their models; sends no prompt")
    so.add_argument("--only", metavar="ID")
    so.add_argument("--progress", action="store_true", help="print one JSON line per source")
    so.set_defaults(func=cmd_sources)
    c = add("chat", help="ask a question about a scanned repository")
    c.add_argument("pack")
    c.add_argument("question", nargs="?", help='without it, one line {"question": "..."} is read from stdin')
    c.add_argument("--source", required=True, metavar="ID", help="see `ragpack sources`")
    c.add_argument("--profile", metavar="FOLDER", help="account of Claude Code")
    c.add_argument("--model")
    c.add_argument("--effort")
    c.add_argument("--chat", metavar="ID", help="go on with this chat")
    c.add_argument("--people", action="store_true", help="let the model see who changed which module")
    c.add_argument("--eval", action="store_true", help="ask the questions of wrong answers, and of --questions, again")
    c.add_argument("--questions", type=Path, metavar="FILE", help='JSON list of {"question", "evidence": [path], "trap": bool}')
    c.set_defaults(func=cmd_chat)
    h = add("chats", help="earlier chats of a pack")
    h.add_argument("pack")
    one = h.add_mutually_exclusive_group()
    one.add_argument("--show", metavar="ID")
    one.add_argument("--delete", metavar="ID")
    one.add_argument("--delete-all", action="store_true")
    one.add_argument("--rate", nargs=3, metavar=("ID", "TURN", "right|wrong|none"))
    h.set_defaults(func=cmd_chats)
    p = add("person", help="who knows what, and the handover and review skill of one person")
    p.add_argument("action", choices=["list", "study", "show", "delete"])
    p.add_argument("pack")
    p.add_argument("person", nargs="?", metavar="ID")
    p.add_argument("--consent", action="store_true", help="this person agreed; needed for everybody but you")
    p.add_argument("--login", help="their account on GitHub or Bitbucket; default: the author of their newest commit")
    writer_flags(p)
    p.set_defaults(func=cmd_person)
