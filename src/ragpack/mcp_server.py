"""MCP server (stdio). Thin wrappers; every result is passed through secret redaction."""

import json
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from ragpack import evaluate, index, writeback
from ragpack import pack as pk
from ragpack.paths import resolve_pack
from ragpack.redact import redact_value

server = MCPServer(
    "ragpack",
    instructions=(
        "ragpack builds a RAG Pack for a local git repository. Workflow: call scan(repo), then for "
        "each pending document read get_codemap/get_doc(pack, 'tree')/read_file and call write_doc with "
        "cited Markdown ([path:start-end] after each fact; the brief of concepts asks for JSON instead); "
        "fix any citation_errors it returns. Then call build_index and use query to answer questions about "
        "the repository. Before or after "
        "editing code, impact(pack) lists the changed files, the modules and documents they affect and "
        "the files that import them. The write-pending-docs prompt walks through the whole workflow."
    ),
)


def _out(obj) -> str:
    # Strings are redacted before serialising: JSON escaping would hide the quotes patterns look for.
    # Compact separators: whitespace costs agent tokens and carries no information.
    return redact_value(obj) if isinstance(obj, str) else json.dumps(redact_value(obj), separators=(",", ":"))


@server.tool()
def scan(repo: str, profile: str = "standard") -> str:
    """Scan a local git repository. Returns the pack location, summary and pending documents with briefs.

    Profiles: quick (2,000 files, 20 MB, gitleaks only, 60 s); standard, the default (20,000 files, 200 MB,
    gitleaks + osv-scanner + semgrep, 300 s); deep (100,000 files, 1 GB, all checks, every module, 1200 s).
    """
    return _out(pk.scan(Path(repo), profile))


def _doc_text(pack: Path, doc_id: str) -> str:
    """Body of a pack document listed in the manifest (ids outside it, such as '../x', are refused)."""
    ids = [d["id"] for d in pk.load_manifest(pack)["documents"]]
    if doc_id not in ids:
        raise ValueError(f"unknown document {doc_id!r}; documents: {', '.join(ids)}")
    path = pk.doc_path(pack, doc_id)
    if not path.is_file():
        raise ValueError(f"document {doc_id!r} is pending: write it with write_doc first")
    from ragpack import concepts
    rows = [f"- {r['doc_id']} ({r['title']}): {r['why']}" for r in concepts.related(pack).get(doc_id, [])]
    return pk.read_document(path)[1] + ("\n\n## Related documents\n\n" + "\n".join(rows) + "\n" if rows else "")


@server.tool()
def get_doc(pack: str, doc_id: str) -> str:
    """A pack document as Markdown: tree (annotated folder tree, module dependency graph, most imported
    files), security, overview, concepts, architecture, usage, ops, conventions, modules/<name> or pages/<id>.
    Related documents are listed at the end."""
    return _out(_doc_text(resolve_pack(pack), doc_id))


@server.tool()
def get_tree(pack: str) -> str:
    """Deprecated alias of get_doc(pack, "tree"), kept for one release."""
    return get_doc(pack, "tree")


@server.tool()
def impact(pack: str, base: str | None = None) -> str:
    """Files changed in git (working tree against base, default HEAD, plus untracked files), the modules and
    pack documents they affect, and the files that import them. Paths and ids only, no file content."""
    from ragpack import impact as imp
    return _out(imp.impact(resolve_pack(pack), base))


@server.tool()
def get_codemap(pack: str, module: str | None = None, offset: int = 0, limit: int = 200) -> str:
    """Modules of the repository, or the files and symbols of one module, one page at a time.

    Returns {items, total, offset, next_offset}; call again with offset=next_offset until it is null.
    limit is 1 to 1000 (default 200).
    """
    cmap = pk.load_json(resolve_pack(pack), "codemap.json")
    if module is None:
        items = cmap["modules"]
    else:
        from ragpack.codemap import module_names, module_of
        names = module_names(cmap)
        items = [f for f in cmap["files"] if module_of(f["path"], names) == module]
    offset, limit = max(offset, 0), min(max(limit, 1), 1000)
    end = offset + limit
    return _out({"items": items[offset:end], "total": len(items), "offset": offset,
                 "next_offset": end if end < len(items) else None})


@server.tool()
def read_file(pack: str, path: str, start: int = 1, end: int | None = None, max_tokens: int | None = None) -> str:
    """Line-numbered, secret-redacted text of a scanned file (max 400 lines per call).

    max_tokens: return whole lines up to this many tokens, then a note with the next start line.
    """
    from ragpack.tokens import fit_lines
    return _out(fit_lines(pk.read_file(resolve_pack(pack), path, start, end), max_tokens))


@server.tool()
def get_findings(pack: str, min_severity: str = "low") -> str:
    """Security findings at or above a severity (critical, high, medium, low, info)."""
    from ragpack.security import SEVERITIES
    limit = SEVERITIES.index(min_severity)
    findings = pk.load_json(resolve_pack(pack), "findings.json", [])
    return _out([f for f in findings if SEVERITIES.index(f["severity"]) <= limit])


@server.tool()
def write_doc(pack: str, doc_id: str, title: str, body: str) -> str:
    """Save a pending document. Cite sources as [path:start-end]; returns citation_errors to fix
    (diagram_errors included) and diagram_warnings / support_warnings to review. The body of concepts is
    the JSON object that its brief describes."""
    return _out(pk.write_doc(resolve_pack(pack), doc_id, title, body))


@server.tool()
def build_index(pack: str) -> str:
    """Rebuild chunks, embeddings, llms.txt and llms-full.txt after writing documents."""
    return _out(index.build(resolve_pack(pack)))


@server.tool()
def query(pack: str, question: str, k: int = 5, max_tokens: int | None = None) -> str:
    """Hybrid keyword and vector search over the pack; returns chunks with citations and token counts.

    max_tokens: keep hits in rank order while their tokens sum to at most this (a first larger hit is cut).
    """
    from ragpack.tokens import budget_hits
    return _out(budget_hits(index.query(resolve_pack(pack), question, k), max_tokens))


@server.tool()
def eval_check(pack: str, items: list[dict]) -> str:
    """Self-evaluation step 1. items: [{question, answer, evidence: ["path:lines"]}] written from source code."""
    return _out(evaluate.eval_check(resolve_pack(pack), items))


@server.tool()
def eval_record(pack: str, verdicts: list[dict]) -> str:
    """Self-evaluation step 2. verdicts: [{index, judge: "supported"|"unsupported"}]; returns the score."""
    return _out(evaluate.eval_record(resolve_pack(pack), verdicts))


@server.tool()
def write_back(pack: str, repo: str, root_pointer: bool = False) -> str:
    """Write a .patch adding the pack, AGENTS.md, CLAUDE.md, SKILL.md and module rules under ragpack/.ai-context/
    (nothing is applied). root_pointer=True also adds one line to the repository's root AGENTS.md or CLAUDE.md.
    """
    return _out(writeback.write_back(resolve_pack(pack), Path(repo), root_pointer=root_pointer))


@server.tool()
def list_packs() -> str:
    """Packs in the data directory with revision, profile and document status."""
    from ragpack import registry
    return _out(registry.list_packs())


# ---------- resources and prompts ----------

def _named_pack(name: str) -> Path:
    """A pack folder of the data directory by its folder name (resource URIs carry names, never paths)."""
    from ragpack.paths import data_dir
    if not name or "/" in name or "\\" in name or name.startswith("."):
        raise ValueError(f"invalid pack name {name!r}")
    return resolve_pack(data_dir() / "packs" / name)


@server.resource("ragpack://packs", name="packs", mime_type="application/json",
                 description="Packs in the data directory; use their folder name in the other resource URIs.")
def packs_resource() -> str:
    from ragpack import registry
    return _out([{**p, "name": Path(p["pack"]).name} for p in registry.list_packs()])


@server.resource("ragpack://packs/{pack}/llms.txt", name="llms.txt", mime_type="text/plain",
                 description="Index of a pack's documents with token counts.")
def llms_resource(pack: str) -> str:
    path = _named_pack(pack) / "llms.txt"
    if not path.is_file():
        raise ValueError("llms.txt not built yet: call build_index")
    return _out(path.read_text(encoding="utf-8"))


@server.resource("ragpack://packs/{pack}/docs/{+doc_id}", name="document", mime_type="text/markdown",
                 description="A pack document (same text as get_doc), e.g. docs/tree or docs/modules/src-app.")
def doc_resource(pack: str, doc_id: str) -> str:
    return _out(_doc_text(_named_pack(pack), doc_id))


@server.prompt(name="write-pending-docs", description="Scan a repository and write its pending documents.")
def write_pending_docs(repo: str, profile: str = "standard") -> str:
    return WRITE_PENDING.format(repo=repo, profile=profile)


WRITE_PENDING = """Build the RAG Pack of the repository at {repo}.

1. Call scan(repo="{repo}", profile="{profile}"). Note the returned `pack` and the `pending` documents with
   their briefs.
2. Read the map once: get_doc(pack, "tree") (folder tree, module dependency graph, most imported files) and
   get_codemap(pack) (modules; pass module=<name> for its files and symbols).
3. For each pending document, in order: read the files its brief names with read_file (use max_tokens on
   large files), then call write_doc(pack, doc_id, title, body). Put a citation [path:start-end] after every
   fact, using the line numbers read_file shows. If write_doc returns citation_errors, fix them and call it
   again. The body of concepts is the JSON object that its brief describes. Do not invent
   facts you did not read; say what is unknown.
4. When no document is pending, call build_index(pack).
5. Check one answer: query(pack, "<a question the docs should answer>") and confirm the hit cites real files.
"""


def main() -> None:
    server.run("stdio")


def chat_main(pack: str, ledger: str, people: bool = False) -> None:
    """The server of one question of the chat: only the tools of chat_tools.Toolbox, tied to one pack."""
    import anyio
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server

    from ragpack.chat_tools import Toolbox
    toolbox = Toolbox(resolve_pack(pack), Path(ledger), people)

    async def list_tools(_context, _params) -> types.ListToolsResult:
        return types.ListToolsResult(tools=[types.Tool(**spec) for spec in toolbox.specs()])

    async def call_tool(_context, params) -> types.CallToolResult:
        text = await anyio.to_thread.run_sync(toolbox.call, params.name, params.arguments or {})
        return types.CallToolResult(content=[types.TextContent(type="text", text=text)], is_error=text.startswith("error: "))

    async def serve() -> None:
        chat = Server("ragpack-chat", on_list_tools=list_tools, on_call_tool=call_tool)
        async with stdio_server() as (read, write):
            await chat.run(read, write, chat.create_initialization_options())

    anyio.run(serve)
