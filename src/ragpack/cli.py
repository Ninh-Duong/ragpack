"""Command line: ragpack <command> [options]. Exit 0 ok, 1 user error, 2 internal failure."""

import argparse
import json
import sys
from pathlib import Path

from ragpack import __version__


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


def _write_docs(args, s: dict, progress, start: float) -> None:
    """With an own model configured, write the pending documents; model errors stay per document."""
    import time

    from ragpack import index, llm, settings
    if args.no_generate or settings.load()["provider"] == "none":
        return
    progress("write docs", "running", round(time.monotonic() - start, 1))
    provider, model, kw = _model_args(argparse.Namespace())
    pack = Path(s["pack"])
    try:
        s["documents"] = llm.generate(pack, provider, model, **kw)
    except Exception as e:  # noqa: BLE001 - e.g. an API error: the deterministic pack stands
        s["documents"] = [{"doc_id": p["doc_id"], "ok": False, "error": f"{type(e).__name__}: {e}"}
                          for p in s["pending"]]
    written = {r["doc_id"] for r in s["documents"] if r["ok"]}
    s["pending"] = [p for p in s["pending"] if p["doc_id"] not in written]
    if written:
        index.build(pack)


def cmd_scan(args):
    import time

    from ragpack.pack import scan

    def progress(stage, status, elapsed):
        if args.progress:
            print(json.dumps({"stage": stage, "status": status, "elapsed": elapsed}), flush=True)

    start = time.monotonic()
    s = scan(Path(args.repo), args.profile, args.out, progress)
    _write_docs(args, s, progress, start)
    if args.progress:  # one JSON object per line, so the app can stream it
        print(json.dumps(s), flush=True)
        return
    pending = ", ".join(p["doc_id"] for p in s["pending"]) or "none"
    docs = "".join(f"\nDocument {r['doc_id']}: {'written' if r['ok'] else r.get('error') or r['citation_errors']}"
                   for r in s.get("documents", []))
    skipped = ", ".join(c["check"] for c in s["skipped_checks"]) or "none"
    _print(args, s, f"Pack: {s['pack']}\nFiles: {s['files']} (skipped {s['skipped_paths']})\n"
                    f"Findings: {s['findings']}\nSkipped checks: {skipped}\nPending documents: {pending}\n"
                    f"Time: {s['budget']['used']}s of {s['budget']['seconds']}s{docs}")


def cmd_generate(args):
    from ragpack import index, llm
    from ragpack.paths import resolve_pack
    pack = resolve_pack(args.pack)
    provider, model, kw = _model_args(args)
    results = llm.generate(pack, provider, model, **kw)
    index.build(pack)
    _print(args, results, "\n".join(f"{r['doc_id']}: {'ok' if r['ok'] else r.get('error') or r['citation_errors']}"
                                    for r in results) or "Nothing to write.")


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
    from ragpack.mcp_server import main
    main()


def cmd_repos(args):
    from ragpack import registry
    if args.remove:
        _print(args, registry.remove(args.remove, args.delete_pack), f"Removed {args.remove}")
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
    else:
        r = settings.load()
    _print(args, r, json.dumps(r, indent=1))


def cmd_show(args):
    from ragpack.pack import doc_path, load_json, load_manifest, read_document
    from ragpack.paths import resolve_pack
    pack = resolve_pack(args.pack)
    manifest = load_manifest(pack)
    docs = {}
    for d in manifest["documents"]:
        p = doc_path(pack, d["id"])
        docs[d["id"]] = {"status": d["status"]}
        if p.is_file():
            docs[d["id"]]["meta"], docs[d["id"]]["body"] = read_document(p)
    _print(args, {"manifest": manifest, "documents": docs, "findings": load_json(pack, "findings.json", []),
                  "eval": load_json(pack, "eval/report.json")})


def cmd_open_citation(args):
    import os
    import shutil
    import subprocess

    from ragpack.pack import load_manifest, repo_root
    from ragpack.paths import resolve_pack
    pack = resolve_pack(args.pack)
    path, _, lines = args.citation.partition(":")
    if path not in load_manifest(pack)["files"]:
        raise ValueError(f"{path} is not a scanned file of this pack")
    target = repo_root(pack) / path
    line = lines.split("-")[0] or "1"
    if shutil.which("code"):
        subprocess.run([shutil.which("code"), "-g", f"{target}:{line}"], check=False)
    elif hasattr(os, "startfile"):
        os.startfile(target)  # noqa: S606 - opens a scanned file with its default app
    else:
        subprocess.run(["xdg-open", str(target)], check=False)
    _print(args, {"opened": str(target), "line": int(line)}, f"Opened {target}:{line}")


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
    r.add_argument("--remove", metavar="PATH")
    r.add_argument("--delete-pack", action="store_true")
    r.set_defaults(func=cmd_repos)
    for name in ("connect", "disconnect"):
        c = add(name, help=f"{name} the ragpack MCP server for an AI client")
        c.add_argument("client", choices=["claude-code", "claude-desktop", "codex", "antigravity"])
        c.set_defaults(func=cmd_connect)
    st = add("settings", help="own-model settings; set-key reads the key from stdin")
    st.add_argument("action", nargs="?", choices=["show", "set", "set-key", "remove-key"], default="show")
    st.add_argument("key", nargs="?")
    st.add_argument("value", nargs="?")
    st.set_defaults(func=cmd_settings)
    sh = add("show", help="everything the app needs to display a pack")
    sh.add_argument("pack")
    sh.set_defaults(func=cmd_show)
    oc = add("open-citation", help="open a cited file at its line")
    oc.add_argument("pack")
    oc.add_argument("citation")
    oc.set_defaults(func=cmd_open_citation)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="ragpack", description="Scan a repository into a RAG Pack.")
    p.add_argument("--version", action="version", version=__version__)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="machine-readable output")
    sub = p.add_subparsers(dest="command", required=True)
    add = lambda name, **kw: sub.add_parser(name, parents=[common], **kw)  # noqa: E731
    s = add("scan", help="deterministic scan of a local git repository")
    s.add_argument("repo")
    s.add_argument("--profile", default="standard", choices=["quick", "standard", "deep"])
    s.add_argument("--out", type=Path)
    s.add_argument("--progress", action="store_true", help="print one JSON line per stage")
    s.add_argument("--no-generate", action="store_true", help="do not write documents with the own model")
    s.set_defaults(func=cmd_scan)
    for name, func, help_ in (("generate", cmd_generate, "write pending documents with your own model"),
                              ("eval", cmd_eval, "self-evaluation with your own model")):
        g = add(name, help=help_)
        g.add_argument("pack")
        g.add_argument("--provider", choices=["claude", "ollama"], help="default: settings, else claude")
        g.add_argument("--model", help="default: settings model for that provider")
        g.add_argument("--ollama-url", help="default: settings ollama_url")
        g.set_defaults(func=func)
    sub.choices["eval"].add_argument("--questions", type=int, default=20)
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
    for name, func in (("profiles", cmd_profiles), ("mcp", cmd_mcp),
                       ("clients", cmd_clients), ("version", cmd_version)):
        add(name).set_defaults(func=func)
    _desktop_commands(add)
    return p


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return args.func(args) or 0  # a command may return its own exit code (check --exit-code)
    except (ValueError, FileNotFoundError) as e:
        print(json.dumps({"error": str(e)}) if args.json else f"error: {e}", file=sys.stdout if args.json else sys.stderr)
        return 1
    except Exception as e:  # noqa: BLE001 - report, do not crash with a traceback
        print(json.dumps({"error": f"{type(e).__name__}: {e}"}) if args.json else f"internal error: {e}",
              file=sys.stdout if args.json else sys.stderr)
        return 2
