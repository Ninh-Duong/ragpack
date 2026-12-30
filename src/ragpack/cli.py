"""Command line: ragpack <command> [options]. Exit 0 ok, 1 user error, 2 internal failure."""

import argparse
import contextlib
import json
import re
import sys
import threading
from pathlib import Path

from ragpack import __version__
from ragpack.settings import WRITERS

PROVIDERS = {"claude-code": "Anthropic"}  # who receives the redacted code when this agent writes
_output = threading.Lock()  # progress comes from several threads; lines must never mix


def _print(args, data, text: str | None = None) -> None:
    if args.json or text is None:
        print(json.dumps(data, indent=1))
    else:
        print(text)


def _model_args(args) -> tuple[str, str | None, dict]:
    """Provider, model and client options: CLI flags first, then the saved settings."""
    from ragpack import settings
    saved = settings.load()
    configured = saved["provider"] if saved["provider"] != "none" else None
    provider = getattr(args, "provider", None) or configured or "claude"
    model = getattr(args, "model", None) or (saved["model"] if provider == configured else None) or None
    return provider, model, {"ollama_url": getattr(args, "ollama_url", None) or saved["ollama_url"]}


def _end_process() -> None:
    """End ragpack and the agents it started, also while worker threads still wait for an answer."""
    import os
    import signal
    os.kill(os.getpid(), signal.SIGTERM)


def _emit(data: dict) -> None:
    """One JSON line of a --progress run, sent at once so the app can stream it."""
    try:
        with _output:
            print(json.dumps(data), flush=True)
    except OSError:  # the reader (the app) is gone: nobody waits for the documents
        _end_process()


def _choose_writer(args, default: str) -> tuple[str, bool]:
    """(writer, chosen): --writer, else the saved setting, else today's default, which counts as not chosen."""
    from ragpack import settings
    writer = args.writer or settings.load()["writer"]
    return (writer, True) if writer else (default, False)


def _agent_choice(args, writer: str):
    """Account, model and effort of the run: the flags, else the saved defaults; None for a writer that is no agent."""
    from ragpack import writers
    flags = (args.agent_profile, args.agent_model, args.effort)
    if writer in writers.AGENTS:
        return writers.choice(writer, *flags, args.light_model)
    if any(f is not None for f in flags):
        raise ValueError("--agent-profile, --agent-model and --effort need --writer claude-code")
    return None


def _not_ready(writer: str, choice) -> str | None:
    """The next step when the writer cannot be used now, else None."""
    from ragpack import writers
    current = writers.state(writer, choice)
    return None if current["state"] == "ready" else current["hint"] or f"{current['name']} is not ready"


def _selection(docs: str | None, pack: Path) -> tuple[list[str], list[str]]:
    """(documents to write, ids the pack does not have) for --docs; omitted means default."""
    from ragpack import llm
    rows = llm.documents(pack)
    if docs in (None, "default"):
        return [d["id"] for d in rows if d["selected"]], []
    if docs == "all":
        return [d["id"] for d in rows if d["status"] != "written"], []
    asked = dict.fromkeys(i.strip() for i in docs.split(",") if i.strip())
    known = [d["id"] for d in rows]
    return [i for i in known if i in asked], [i for i in asked if i not in known]


def _generate(args, pack: Path, writer: str, choice, docs: list[str], progress) -> list[dict]:
    """Run llm.generate with the chosen writer and print its events with --progress."""
    from ragpack import llm
    provider, model, kw = _model_args(args) if writer == "own-model" else (writer, None, {})
    try:
        return llm.generate(pack, provider, model, _emit if args.progress else None, docs, choice, progress,
                            choice.light if choice else args.light_model, **kw)
    except KeyboardInterrupt:
        _end_process()
        raise


def _index_written(pack: Path, results: list[dict], progress) -> None:
    from ragpack import index
    if any(r["ok"] for r in results):
        index.build(pack, on_vectors=progress.index)


def _write_docs(args, s: dict, writer: tuple, stage, progress) -> bool:
    """Write the selected documents after a scan. No writer problem fails the scan; False when the index failed."""
    from ragpack import llm
    name, chosen, choice = writer
    pack = Path(s["pack"])
    todo, unknown = _selection(args.docs, pack)
    if todo:
        stage("write docs", "running", pack=s["pack"], total=len(todo))
    try:
        problem = _not_ready(name, choice) if chosen and todo else None
        s["documents"] = _generate(args, pack, name, choice, todo, progress) if todo and not problem else []
    except Exception as e:  # noqa: BLE001 - e.g. another run holds the pack: the deterministic pack stands
        problem = llm.reason(e)
    if problem:
        s["documents"] = llm.skip_all(todo, problem, _emit if args.progress else None, progress)
    written = {r["doc_id"] for r in s["documents"] if r["ok"]}
    s["pending"] = [p for p in s["pending"] if p["doc_id"] not in written]
    s["documents"] += [{"doc_id": i, "ok": False, "citation_errors": [], "inferred_items": 0, "status": "skipped",
                        "error": "this pack has no such document", "tokens": None} for i in unknown]
    try:
        _index_written(pack, s["documents"], progress)
    except Exception as e:  # noqa: BLE001 - scan and documents are saved; `ragpack index` can repeat this part
        s["skipped_checks"].append({"check": "index", "reason": llm.reason(e)})
        return False
    return True


def _tokens_line(results: list[dict]) -> str:
    tried = [r for r in results if r["status"] != "skipped"]
    if not tried:
        return ""
    known = [r["tokens"] for r in tried if r["tokens"]]
    if not known:
        return "\nTokens used: Unknown"
    rest = f"; Unknown for {len(tried) - len(known)} of {len(tried)} documents" if len(known) < len(tried) else ""
    return f"\nTokens used: {sum(k['input'] for k in known):,} input, {sum(k['output'] for k in known):,} output{rest}"


def _doc_line(r: dict) -> str:
    return f"{r['doc_id']}: {'written' if r['ok'] else r['citation_errors'] or r['error']}"


def _scan_writer(args) -> tuple:
    """(writer, chosen, choice) of a scan, known and checked before it starts."""
    from ragpack import settings
    own = settings.load()["provider"] != "none"
    writer, chosen = ("none", True) if args.no_generate else _choose_writer(args, "own-model" if own else "none")
    return writer, chosen, _agent_choice(args, writer)


def cmd_scan(args):
    import time

    from ragpack.pack import scan
    from ragpack.progress import Progress

    def stage(name, status, elapsed=None, **extra):
        if args.progress:
            elapsed = round(time.monotonic() - start, 1) if elapsed is None else elapsed
            _emit({"stage": name, "status": status, "elapsed": elapsed, **extra})

    start = time.monotonic()
    writer = _scan_writer(args)
    progress = Progress(_emit if args.progress else None, documents=writer[0] != "none", scan=True)
    s = scan(Path(args.repo), args.profile, args.out, stage, progress)
    from ragpack.cli_chat import save_people
    if problem := save_people(Path(args.repo), Path(s["pack"])):
        s["skipped_checks"].append({"check": "people", "reason": problem})
    if writer[0] == "none" or _write_docs(args, s, writer, stage, progress):
        progress.finish()
    if args.progress:  # one JSON object per line, so the app can stream it
        _emit(s)
        return
    pending = ", ".join(p["doc_id"] for p in s["pending"]) or "none"
    results = s.get("documents", [])
    docs = "".join(f"\nDocument {_doc_line(r)}" for r in results) + _tokens_line(results)
    skipped = ", ".join(c["check"] for c in s["skipped_checks"]) or "none"
    _print(args, s, f"Pack: {s['pack']}\nFiles: {s['files']} (skipped {s['skipped_paths']})\n"
                    f"Findings: {s['findings']}\nSkipped checks: {skipped}\nPending documents: {pending}\n"
                    f"Time: {s['budget']['used']}s of {s['budget']['seconds']}s{docs}")


def _generate_writer(args) -> tuple:
    """(writer, choice) of `generate`; own-model flags without --writer mean the own model, as before --writer existed."""
    own_flags = args.provider or args.model or args.ollama_url
    writer, chosen = ("own-model", False) if own_flags and not args.writer else _choose_writer(args, "own-model")
    if own_flags and writer != "own-model":
        raise ValueError("--provider, --model and --ollama-url need --writer own-model")
    if writer == "none":
        raise ValueError("no writer chosen; use --writer claude-code or --writer own-model")
    choice = _agent_choice(args, writer)
    problem = _not_ready(writer, choice) if chosen and not args.provider else None
    if problem:
        raise ValueError(problem)
    return writer, choice


def cmd_generate(args):
    from ragpack.paths import resolve_pack
    from ragpack.progress import Progress
    pack, (writer, choice) = resolve_pack(args.pack), _generate_writer(args)
    known, unknown = _selection(args.docs, pack)
    progress = Progress(_emit if args.progress else None, documents=True, scan=False)
    results = _generate(args, pack, writer, choice, known + unknown, progress)  # refuses unknown ids
    _index_written(pack, results, progress)
    progress.finish()
    if args.progress:
        _emit({"documents": results})
        return
    _print(args, results, "\n".join(_doc_line(r) for r in results) + _tokens_line(results) or "Nothing to write.")


def cmd_documents(args):
    from ragpack import llm
    from ragpack.paths import resolve_pack
    rows = llm.documents(resolve_pack(args.pack))
    lines = [f"{'x' if d['selected'] else ' '} {d['status']:<8} {d['tokens']:>9,}  {d['id']}" for d in rows]
    total = sum(d["tokens"] for d in rows if d["selected"])
    _print(args, rows, "\n".join([*lines, f"x: written by default, {total:,} input tokens (estimate)"]))


def cmd_skill(args):
    from ragpack import agentfiles
    from ragpack.paths import resolve_pack
    path = str(agentfiles.write_skill(resolve_pack(args.pack), args.out))
    _print(args, {"path": path}, f"Wrote {path}")


def _agent_row(agent_id: str) -> dict:
    from ragpack import settings, writers
    return {"id": agent_id, "name": writers.WRITERS[agent_id][0], "provider": PROVIDERS[agent_id], "single_account": False,
            "profiles": writers.profiles(agent_id), "defaults": settings.agent(agent_id)}


def _agent_text(a: dict) -> str:
    signed = {True: "signed in", False: "not signed in", None: "sign-in unknown"}
    d = a["defaults"]
    lines = [f"{a['id']}: {a['name']} ({a['provider']})", f"  defaults: profile {d['profile'] or 'default account'}, "
             f"model {d['model'] or 'default'}, effort {d['effort']}, modules by {d['light'] or 'the same model'}"]
    return "\n".join(lines + [f"  {p['name']}: {signed[p['signed_in']]} {p['path']}".rstrip() for p in a["profiles"]])


def cmd_agents(args):
    from ragpack import settings, writers
    flags = (args.profile, args.model, args.effort, args.light)
    if args.action == "set":
        if not args.agent:
            raise ValueError("name the agent: ragpack agents set <id>")
        r = settings.set_agent(args.agent, *flags)
        _print(args, r, json.dumps(r, indent=1))
        return
    if any(f is not None for f in flags):
        raise ValueError("--profile, --model, --effort and --light need: ragpack agents set <id>")
    r = {"default": settings.load()["writer"], "agents": [_agent_row(i) for i in writers.AGENTS]}
    _print(args, r, "\n".join([f"Default: {r['default'] or 'not chosen'}", *map(_agent_text, r["agents"])]))


def cmd_usage(args):
    from ragpack import settings, usage
    saved = settings.agent(args.agent)["profile"]  # also refuses an unknown agent
    r = usage.read(args.agent, saved if args.profile is None else args.profile)
    limits = [f"{x['name']}: {'Unknown' if x['left'] is None else str(x['left']) + '% left'}"
              + (f", resets {x['resets_at']}" if x["resets_at"] else "") for x in r["limits"]]
    models = [f"model {m['id']}: {', '.join(m['efforts'])}" for m in r["models"]]
    _print(args, r, "\n".join([*(limits or ["Usage: Unknown"]), *([r["hint"]] if r["hint"] else []), *models]))


def _check_line(c: dict) -> str:
    return f"{c['name']}: {c['state']}{' (default)' if c['default'] else ''} {c['hint']}".rstrip()


def cmd_health(args):
    """Check the agents without a model request; an agent that fails its check is a result, not an error."""
    from ragpack import health, settings
    found = health.checks((lambda c: _emit({"event": "check", **c})) if args.progress else None)
    r = {"version": __version__, "default": settings.load()["writer"], "checks": found}
    if args.progress:
        _emit(r)
        return
    _print(args, r, "\n".join([f"ragpack {r['version']}", *map(_check_line, found)]))


def cmd_writers(args):
    from ragpack import writers
    rows = writers.states()
    _print(args, rows, "\n".join(f"{w['id']:<12} {w['state']:<15} {w['hint']}".rstrip() for w in rows))


def cmd_index(args):
    from ragpack import index
    from ragpack.paths import resolve_pack
    r = index.build(resolve_pack(args.pack))
    _print(args, r, f"{r['chunks']} chunks; vector search {'on' if r['vector_search'] else 'off'}")


def cmd_query(args):
    from ragpack import index
    from ragpack.paths import resolve_pack
    from ragpack.tokens import budget_hits
    hits = budget_hits(index.query(resolve_pack(args.pack), args.question, args.k), args.max_tokens)
    _print(args, hits, "\n\n".join(f"[{h['chunk_id']}] cites {', '.join(h['citations'])}\n{h['text'][:400]}"
                                   for h in hits) or "No results.")


def cmd_impact(args):
    from ragpack.impact import impact
    from ragpack.paths import resolve_pack
    r = impact(resolve_pack(args.pack), args.base)
    _print(args, r, f"Changed against {r['base']}: {', '.join(r['changed']) or 'nothing'}\n"
                    f"Modules: {', '.join(r['modules']) or 'none'}\nDocuments: {', '.join(r['documents']) or 'none'}\n"
                    f"Importers: {', '.join(r['importers']) or 'none'}")


def cmd_eval(args):
    from ragpack import llm
    from ragpack.paths import resolve_pack
    provider, model, kw = _model_args(args)
    r = llm.evaluate_with_model(resolve_pack(args.pack), provider, args.questions, model, **kw)
    _print(args, r, f"Score {r['score']}: {r['supported']} of {r['total']} supported")


def cmd_writeback(args):
    from ragpack.paths import resolve_pack
    from ragpack.writeback import write_back
    r = write_back(resolve_pack(args.pack), Path(args.repo), args.patch, args.root_pointer)
    pointer = f" Root pointer line added to {r['root_pointer']}." if r["root_pointer"] else ""
    _print(args, r, f"Patch written: {r['patch_path']} ({len(r['files'])} files).{pointer} "
                    f"Review, then apply with: git apply <patch>")


def cmd_profiles(args):
    from ragpack.profiles import PROFILES
    _print(args, PROFILES, "\n".join(f"{n}: up to {p['max_files']} files, {p['max_bytes'] // 1024**2} MB, "
                                     f"checks {', '.join(p['checks'])}, budget {p['budget_seconds']}s"
                                     for n, p in PROFILES.items()))


def cmd_version(args):
    _print(args, {"version": __version__}, __version__)


def cmd_mcp(args):
    from ragpack import mcp_server
    if args.chat:
        if not args.ledger:
            raise ValueError("--chat needs --ledger")
        return mcp_server.chat_main(args.chat, args.ledger, args.people)
    mcp_server.main()


ENTRY_KEPT = "The repository list could not be changed, so the entry is still there. Remove it later: ragpack repos --remove"


def _removed_text(repo: str, pack: str, r: dict) -> str:
    from ragpack import storage
    if r.get("entry_kept"):
        return f"The data of {repo} is deleted: {pack}\n{ENTRY_KEPT} {repo}"
    if r["pack_deleted"]:
        data = f"Its data is deleted: {pack}"
    elif not Path(pack).is_dir():
        data = f"There was no data left: {pack}"
    elif storage.is_outside(Path(pack)):
        data = f"Its data stays in the folder {pack}, and ragpack no longer lists it."
    else:
        data = f"Its data is kept: {pack}"
    return f"Removed {repo} from the list. {data}"


def cmd_repos(args):
    from ragpack import registry
    if args.move:
        from ragpack import storage
        r = storage.move(*args.move)
        _print(args, r, f"{r['path']} now has the pack {r['pack']}")
        return
    if args.remove:
        target = str(Path(args.remove).resolve())
        pack = next((e["pack"] for e in registry.load() if e["path"] == target), "")
        r = registry.remove(args.remove, args.delete_pack)
        _print(args, r, _removed_text(args.remove, pack, r))
        return
    repos = registry.list_repos()
    _print(args, repos, "\n".join(f"{r['status']:<10} {r['name']:<20} {r['profile']:<8} {r['last_scan']}  {r['path']}"
                                  for r in repos) or "No repositories yet.")


def cmd_clients(args):
    from ragpack import clients
    rows = clients.list_clients()
    _print(args, rows, "\n".join(f"{c['client']:<15} {c['status']:<14} {c['config_path']}" for c in rows))


def cmd_connect(args):
    from ragpack import clients
    r = clients.set_connection(args.client, args.command == "connect")
    _print(args, r, f"{r['client']}: {r['status']}. Restart the client to apply.")


def cmd_settings(args):
    from ragpack import settings
    if args.action == "set":
        r = settings.set_value(args.key, args.value)
    elif args.action == "set-key":
        r = settings.set_key(sys.stdin.readline())
    elif args.action == "remove-key":
        r = settings.remove_key()
    elif args.action == "set-token":
        r = settings.set_token(args.key, sys.stdin.readline())
    elif args.action == "remove-token":
        r = settings.remove_token(args.key)
    else:
        r = settings.load()
    _print(args, r, json.dumps(r, indent=1))


def cmd_show(args):
    from ragpack.concepts import related
    from ragpack.pack import doc_path, load_json, load_manifest, read_document
    from ragpack.paths import resolve_pack
    pack = resolve_pack(args.pack)
    manifest, links, docs = load_manifest(pack), related(pack), {}
    for d in manifest["documents"]:
        p = doc_path(pack, d["id"])
        docs[d["id"]] = {"status": d["status"]}
        if p.is_file():
            docs[d["id"]]["meta"], docs[d["id"]]["body"] = read_document(p)
            docs[d["id"]]["related"] = links.get(d["id"], [])
    _print(args, {"manifest": manifest, "documents": docs, "findings": load_json(pack, "findings.json", []),
                  "eval": load_json(pack, "eval/report.json")})


def cmd_open_citation(args):
    from ragpack import programs
    from ragpack.pack import load_manifest, repo_root
    from ragpack.paths import resolve_pack
    from ragpack.storage import open_path
    pack = resolve_pack(args.pack)
    path, _, lines = args.citation.partition(":")
    if path not in load_manifest(pack)["files"]:
        raise ValueError(f"{path} is not a scanned file of this pack")
    target = repo_root(pack) / path
    line = int(lines.split("-")[0] or "1")
    if editor := programs.vscode():
        programs.start([editor, "-g", f"{target}:{line}"])
    else:
        target = target.parent  # the default program of a script would run it
        open_path(target)
    _print(args, {"opened": str(target), "line": line}, f"Opened {target}" + (f":{line}" if editor else ""))


def cmd_open_link(args):
    """Open a web address from a document in the browser; documents are untrusted, so nothing but http(s) passes."""
    import webbrowser
    from urllib.parse import urlsplit
    parts = urlsplit(args.url)  # it drops some control characters, so the text itself is checked too
    if parts.scheme not in ("http", "https") or not parts.hostname or re.search(r"[\x00-\x20\x7f\\]", args.url):
        raise ValueError("only http and https links are opened")
    if not webbrowser.open(args.url):
        raise ValueError("no browser could be opened")
    _print(args, {"opened": args.url}, f"Opened {args.url}")


def _bytes(n: float) -> str:
    for unit in ("B", "KB", "MB"):
        if n < 1024:
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def _pack_line(p: dict) -> str:
    documents = ", ".join(f"{n} {status}" for status, n in p["documents"].items()) or "no documents"
    state = ("unfinished deletion" if p["unfinished"] else "damaged, or its first scan is running" if p["damaged"]
             else documents) + ("" if p["listed"] or p["unfinished"] else ", not in the list")
    return f"{_bytes(p['bytes']):>10}  {p['repo']}: {state}\n{'':>12}{p['pack']}"


def cmd_storage(args):
    from ragpack import storage
    if args.pack:
        p = storage.info(storage.locate(args.pack))
        _print(args, p, _pack_line(p))
        return
    r = storage.overview()
    lines = [f"Data folder: {r['data_dir']} ({_bytes(r['bytes'])})", *map(_pack_line, r["packs"])]
    lines += [f"{'damaged' if m['exists'] else 'missing':>10}  {m['name']}: {m['path']}\n{'':>12}{m['pack']}"
              for m in r["missing"]]
    _print(args, r, "\n".join(lines))


def cmd_open_folder(args):
    from ragpack import storage
    path = str(storage.open_folder(args.pack))
    _print(args, {"opened": path}, f"Opened {path}")


def cmd_copy(args):
    from ragpack import storage
    r = storage.copy(args.pack, args.folder, args.docs_only)
    if args.open:
        try:
            storage.open_path(Path(r["path"]))
        except OSError:  # the copy is saved all the same
            r["opened"] = False
    closed = "\nThe folder could not be opened." if r.get("opened") is False else ""
    _print(args, r, f"Saved {r['files']} files ({_bytes(r['bytes'])}) to {r['path']}\n"
                    f"Documents not written: {r['not_written']}, out of date: {r['stale']}{closed}")


def _confirmed(args, pack: Path) -> bool:
    if args.yes:
        return True
    needs_yes = f"nothing was deleted; add --yes to confirm that {pack} is deleted"
    if args.json or not (sys.stdin and sys.stdin.isatty()):
        raise ValueError(needs_yes)
    from ragpack import storage
    print(f"This deletes the data of {_pack_line(storage.info(pack)).strip()}\nThe repository itself is not changed.")
    try:
        return input("Delete it? [y/N] ").strip().lower() in ("y", "yes")
    except EOFError:  # Windows calls the null device a terminal
        raise ValueError(needs_yes)


def cmd_delete(args):
    from ragpack import storage
    pack = storage.locate(args.pack)
    if not _confirmed(args, pack):
        print("Nothing was deleted.")
        return 1
    r = storage.delete(pack)
    if args.with_chats:
        from ragpack import chat, people
        chat.delete(pack)
        people.delete(pack)
    kept = f"\nThe folder stays, because it holds other files: {', '.join(r['kept'][:5])}" if r.get("kept") else ""
    entry = f"\n{ENTRY_KEPT} <repository>" if r.get("entry_kept") else ""
    _print(args, r, f"Deleted {pack} ({_bytes(r['bytes'])} freed).{kept}{entry}")


def _check_text(r: dict) -> str:
    lines = [f"Documents: {r['documents']} checked, {r['fresh']} fresh"]
    lines += [f"stale {s['doc_id']}: {'; '.join(s['reasons'])}" for s in r["stale"]]
    lines += [f"broken {b['doc_id']} [{b['citation']}]: {b['reason']}" for b in r["broken_citations"]]
    lines += [f"moved {m['doc_id']} [{m['citation']}] -> {m['now']} (rescan to re-anchor)" for m in r["moved_citations"]]
    return "\n".join(lines + ["OK" if r["ok"] else "Stale documents or broken citations found."])


def cmd_check(args):
    """Compare a pack with the repository as it is now; exit 1 with --exit-code when it is not fresh."""
    from ragpack import freshness
    from ragpack.paths import resolve_pack
    r = freshness.report(resolve_pack(args.pack))
    _print(args, r, _check_text(r))
    return 1 if args.exit_code and not r["ok"] else 0


def _desktop_commands(add) -> None:
    """Commands the desktop app calls: repository list, client connections, settings, pack view."""
    r = add("repos", help="scanned repositories and their status")
    change = r.add_mutually_exclusive_group()
    change.add_argument("--remove", metavar="PATH")
    change.add_argument("--move", nargs=2, metavar=("OLD", "NEW"), help="keep the pack of a repository that was moved")
    r.add_argument("--delete-pack", action="store_true")
    r.set_defaults(func=cmd_repos)
    for name in ("connect", "disconnect"):
        c = add(name, help=f"{name} the ragpack MCP server for an AI client")
        c.add_argument("client", choices=["claude-code", "claude-desktop", "codex", "antigravity"])
        c.set_defaults(func=cmd_connect)
    st = add("settings", help="writer and own-model settings; set-key and set-token read the secret from stdin")
    st.add_argument("action", nargs="?", default="show",
                    choices=["show", "set", "set-key", "remove-key", "set-token", "remove-token"])
    st.add_argument("key", nargs="?", help="for a token: github or bitbucket")
    st.add_argument("value", nargs="?")
    st.set_defaults(func=cmd_settings)
    sh = add("show", help="everything the app needs to display a pack")
    sh.add_argument("pack")
    sh.set_defaults(func=cmd_show)
    oc = add("open-citation", help="open a cited file at its line")
    oc.add_argument("pack")
    oc.add_argument("citation")
    oc.set_defaults(func=cmd_open_citation)
    ol = add("open-link", help="open a web link of a document in the browser")
    ol.add_argument("url")
    ol.set_defaults(func=cmd_open_link)


def _storage_commands(add) -> None:
    """Where the data is, a copy to study, and deletion. Not offered to agents through MCP."""
    st = add("storage", help="where packs are stored, their size, and packs that are not in the list")
    st.add_argument("pack", nargs="?")
    st.set_defaults(func=cmd_storage)
    o = add("open-folder", help="show the data folder or a pack in the file manager")
    o.add_argument("pack", nargs="?")
    o.set_defaults(func=cmd_open_folder)
    c = add("copy", help="save a copy of a pack without local paths in a new folder")
    c.add_argument("pack")
    c.add_argument("folder", help="existing folder that gets the copy")
    c.add_argument("--docs-only", action="store_true", help="only the Markdown documents and a start page")
    c.add_argument("--open", action="store_true", help="show the copy in the file manager")
    c.set_defaults(func=cmd_copy)
    d = add("delete", help="delete the data of a pack; the repository is not changed")
    d.add_argument("pack")
    d.add_argument("--yes", action="store_true", help="do not ask; needed with --json or without a terminal")
    d.add_argument("--with-chats", action="store_true", help="also its chats and the data about people")
    d.set_defaults(func=cmd_delete)


def _agent_commands(add) -> None:
    """Agents that write documents: their defaults, remaining usage and state."""
    a = add("agents", help="agents with their accounts and defaults; set <id> saves the defaults")
    a.add_argument("action", nargs="?", choices=["set"])
    a.add_argument("agent", nargs="?")
    a.add_argument("--profile", help='folder of the account; "" for the default account')
    a.add_argument("--model", help='"" for the default model of the agent')
    a.add_argument("--effort", help="low, medium, high, xhigh or max")
    a.add_argument("--light", metavar="NAME", help='lighter model for module documents; "" for the same model')
    a.set_defaults(func=cmd_agents)
    u = add("usage", help="what is left of the plan, and the models of the agent; starts no model request")
    u.add_argument("agent")
    u.add_argument("--profile", help='default: the saved profile; "" for the default account')
    u.set_defaults(func=cmd_usage)
    h = add("health", help="check ragpack and the agents; starts no model request")
    h.add_argument("--progress", action="store_true", help="print one JSON line per check")
    h.set_defaults(func=cmd_health)
    d = add("documents", help="documents a model writes, with their estimated input tokens")
    d.add_argument("pack")
    d.set_defaults(func=cmd_documents)
    k = add("skill", help="write a SKILL.md with the commands and conventions of the repository")
    k.add_argument("pack")
    k.add_argument("--out", type=Path, required=True, metavar="FOLDER")
    k.set_defaults(func=cmd_skill)


def _writer_flags(p) -> None:
    p.add_argument("--writer", choices=WRITERS, help="who writes the documents; default: settings")
    p.add_argument("--agent-profile", metavar="FOLDER",
                   help='account of the agent, for this run; default: saved profile, "" for the default account')
    p.add_argument("--agent-model", metavar="NAME", help='model of the agent, for this run; "" for its default model')
    p.add_argument("--effort", help="effort of the agent, for this run: low, medium, high, xhigh or max")
    p.add_argument("--light-model", metavar="NAME", help='model for module documents, for this run; "" for the same model')
    p.add_argument("--docs", metavar="default|all|ID,ID",
                   help="documents to write; default: pending and stale ones without modules of tests, docs, specs and "
                        "hidden folders; all: every pending and stale one; ids: these, also when already written")


def _write_commands(add, sub) -> None:
    """Commands that call a writer or a model."""
    s = add("scan", help="deterministic scan of a local git repository")
    s.add_argument("repo")
    s.add_argument("--profile", default="standard", choices=["quick", "standard", "deep"])
    s.add_argument("--out", type=Path)
    s.add_argument("--progress", action="store_true", help="print one JSON line per stage")
    s.add_argument("--no-generate", action="store_true", help="same as --writer none")
    s.set_defaults(func=cmd_scan)
    for name, func, help_ in (("generate", cmd_generate, "write pending and stale documents"),
                              ("eval", cmd_eval, "self-evaluation with your own model")):
        g = add(name, help=help_)
        g.add_argument("pack")
        g.add_argument("--provider", choices=["claude", "ollama"], help="default: settings, else claude")
        g.add_argument("--model", help="default: settings model for that provider")
        g.add_argument("--ollama-url", help="default: settings ollama_url")
        g.set_defaults(func=func)
    sub.choices["eval"].add_argument("--questions", type=int, default=20)
    sub.choices["generate"].add_argument("--progress", action="store_true", help="print one JSON line per event")
    for name in ("scan", "generate"):
        _writer_flags(sub.choices[name])


def parser() -> argparse.ArgumentParser:
    from ragpack import cli_chat
    p = argparse.ArgumentParser(prog="ragpack", description="Scan a repository into a RAG Pack.")
    p.add_argument("--version", action="version", version=__version__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    sub = p.add_subparsers(dest="command", required=True)
    add = lambda name, **kw: sub.add_parser(name, parents=[common], **kw)  # noqa: E731
    _write_commands(add, sub)
    i = add("index", help="rebuild chunks, embeddings and llms.txt")
    i.add_argument("pack")
    i.set_defaults(func=cmd_index)
    q = add("query", help="search a pack")
    q.add_argument("pack")
    q.add_argument("question")
    q.add_argument("-k", type=int, default=5)
    q.add_argument("--max-tokens", type=int, help="return hits whose tokens sum to at most this")
    q.set_defaults(func=cmd_query)
    im = add("impact", help="changed files and the modules, documents and importers they affect")
    im.add_argument("pack")
    im.add_argument("--base", help="git revision to compare the working tree with (default HEAD)")
    im.set_defaults(func=cmd_impact)
    w = add("writeback", help="write a .patch adding the pack to the repository")
    w.add_argument("pack")
    w.add_argument("repo")
    w.add_argument("--patch", type=Path)
    w.add_argument("--root-pointer", action="store_true",
                   help="also add one line pointing to the pack to the root AGENTS.md or CLAUDE.md")
    w.set_defaults(func=cmd_writeback)
    c = add("check", help="report stale documents and broken citations (for CI)")
    c.add_argument("pack")
    c.add_argument("--exit-code", action="store_true", help="exit 1 when documents are stale or citations broken")
    c.set_defaults(func=cmd_check)
    m = add("mcp", help="MCP server for AI clients")
    m.add_argument("--chat", metavar="PACK", help="only the read-only tools of the chat, for this pack")
    m.add_argument("--ledger", metavar="FILE", help="with --chat: where every tool call is noted")
    m.add_argument("--people", action="store_true", help="with --chat: also who changed which module")
    m.set_defaults(func=cmd_mcp)
    for name, func in (("profiles", cmd_profiles),
                       ("clients", cmd_clients), ("writers", cmd_writers), ("version", cmd_version)):
        add(name).set_defaults(func=func)
    _agent_commands(add)
    _desktop_commands(add)
    _storage_commands(add)
    cli_chat.register(add, _writer_flags)
    return p


def _utf8() -> None:
    """Pipes of Windows use the code page of the computer, which cannot hold every language."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and not stream.isatty():
            with contextlib.suppress(OSError, ValueError):  # already read, or closed
                stream.reconfigure(encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    _utf8()
    args = parser().parse_args(argv)
    try:
        return args.func(args) or 0  # a command may return its own exit code (check --exit-code)
    except (ValueError, FileNotFoundError) as e:
        left = {"left": e.left} if hasattr(e, "left") else {}  # a deletion that failed
        print(json.dumps({"error": str(e), **left}) if args.json else f"error: {e}",
              file=sys.stdout if args.json else sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001 - report, do not crash with a traceback
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}) if args.json else f"internal error: {e}",
              file=sys.stdout if args.json else sys.stderr)
        return 2
