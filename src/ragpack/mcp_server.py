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
        "each pending document read get_codemap/get_tree/read_file and call write_doc with cited "
        "Markdown ([path:start-end] after each fact); fix any citation_errors it returns. Then "
        "call build_index and use query to answer questions about the repository."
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


@server.tool()
def get_tree(pack: str) -> str:
    """Annotated folder tree of the scanned repository (Markdown)."""
    return _out(pk.read_document(pk.doc_path(resolve_pack(pack), "tree"))[1])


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
        from ragpack.codemap import module_of
        items = [f for f in cmap["files"] if module_of(f["path"]) == module]
    offset, limit = max(offset, 0), min(max(limit, 1), 1000)
    end = offset + limit
    return _out({"items": items[offset:end], "total": len(items), "offset": offset,
                 "next_offset": end if end < len(items) else None})


@server.tool()
def read_file(pack: str, path: str, start: int = 1, end: int | None = None) -> str:
    """Line-numbered, secret-redacted text of a scanned file (max 400 lines per call)."""
    return _out(pk.read_file(resolve_pack(pack), path, start, end))


@server.tool()
def get_findings(pack: str, min_severity: str = "low") -> str:
    """Security findings at or above a severity (critical, high, medium, low, info)."""
    from ragpack.security import SEVERITIES
    limit = SEVERITIES.index(min_severity)
    findings = pk.load_json(resolve_pack(pack), "findings.json", [])
    return _out([f for f in findings if SEVERITIES.index(f["severity"]) <= limit])


@server.tool()
def write_doc(pack: str, doc_id: str, title: str, body: str) -> str:
    """Save a pending document. Cite sources as [path:start-end]; returns citation_errors to fix."""
    return _out(pk.write_doc(resolve_pack(pack), doc_id, title, body))


@server.tool()
def build_index(pack: str) -> str:
    """Rebuild chunks, embeddings, llms.txt and llms-full.txt after writing documents."""
    return _out(index.build(resolve_pack(pack)))


@server.tool()
def query(pack: str, question: str, k: int = 5) -> str:
    """Hybrid keyword and vector search over the pack; returns chunks with citations."""
    return _out(index.query(resolve_pack(pack), question, k))


@server.tool()
def eval_check(pack: str, items: list[dict]) -> str:
    """Self-evaluation step 1. items: [{question, answer, evidence: ["path:lines"]}] written from source code."""
    return _out(evaluate.eval_check(resolve_pack(pack), items))


@server.tool()
def eval_record(pack: str, verdicts: list[dict]) -> str:
    """Self-evaluation step 2. verdicts: [{index, judge: "supported"|"unsupported"}]; returns the score."""
    return _out(evaluate.eval_record(resolve_pack(pack), verdicts))


@server.tool()
def write_back(pack: str, repo: str) -> str:
    """Write a .patch adding the pack under ragpack/.ai-context/ in the repository (nothing is applied)."""
    return _out(writeback.write_back(resolve_pack(pack), Path(repo)))


@server.tool()
def list_packs() -> str:
    """Packs in the data directory with revision, profile and document status."""
    from ragpack import registry
    return _out(registry.list_packs())


def main() -> None:
    server.run("stdio")
