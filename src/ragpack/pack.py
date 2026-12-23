"""Pack format: manifest, documents with JSON frontmatter, citation checks, and the scan pipeline."""

import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path

from ragpack import __version__, codemap, ingest, jsonio, profiles, security
from ragpack.paths import pack_dir_for, path_hash
from ragpack.redact import lines_of, redact_text, scrub_paths

PACK_FORMAT_VERSION = "1.2"
MODEL_DOCS = ["overview", "architecture", "usage", "ops"]
BRIEFS = {
    "overview": "What the repository does, who it is for, its main features and tech stack. "
                "Cite the README and entry points.",
    "architecture": "Components, how they interact, data flow and entry points. "
                    "Include at least one Mermaid diagram. Use get_codemap.",
    "usage": "How to use it: commands, public APIs, configuration options, examples. Cite the source.",
    "ops": "Install, configure (environment variables, config files), run, test, build and deploy. "
           "Cite build files, scripts and CI configuration.",
    "module": "Purpose of module {name}, its main files and symbols, how other modules use it. "
              "Include a Mermaid diagram. Files: {files}",
}
CITATION = re.compile(r"\[([^\[\]\s:]+)(?::(\d+)(?:-(\d+))?)?\](?!\()")
FILE_EXTENSION = re.compile(r"\.[A-Za-z][A-Za-z0-9]*$")
INFERRED = "*(inferred)*"
MAX_READ_LINES = 400


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def load_manifest(pack: Path) -> dict:
    manifest = jsonio.read_json(pack / "manifest.json")
    if manifest is None:
        raise FileNotFoundError(f"no manifest in {pack.name}; run 'ragpack scan' first")
    return manifest


def save_manifest(pack: Path, manifest: dict) -> None:
    """Atomic write; callers doing read-modify-write hold jsonio.locked(pack / "manifest.json")."""
    jsonio.write_json(pack / "manifest.json", manifest)


def load_json(pack: Path, name: str, default=None):
    return jsonio.read_json(pack / name, default)


def doc_path(pack: Path, doc_id: str) -> Path:
    return pack / "docs" / f"{doc_id}.md"


def write_document(pack: Path, meta: dict, body: str) -> None:
    p = doc_path(pack, meta["id"])
    p.parent.mkdir(parents=True, exist_ok=True)
    from ragpack import tokens
    meta = {**meta, "tokens": tokens.count(body.strip())}  # format 1.2: agents see the cost before reading
    p.write_text(f"---\n{json.dumps(meta)}\n---\n{body.strip()}\n", encoding="utf-8")


def read_document(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    _, front, body = text.split("---\n", 2)
    return json.loads(front), body


def module_doc_id(name: str) -> str:
    return "modules/" + (re.sub(r"[^\w.-]+", "-", name).strip("-") or "root")


# ---------- citations ----------

def check_citations(body: str, line_counts: dict[str, int]) -> tuple[str, list[str], list[str], int]:
    """Return (body with inferred labels, citations, errors, inferred item count)."""
    cites, errors = [], []
    for m in CITATION.finditer(body):
        path, start, end = m.group(1), m.group(2), m.group(3) or m.group(2)
        if path not in line_counts:
            if "/" in path or FILE_EXTENSION.search(path):  # skip version-like text such as [3.11]
                errors.append(f"{m.group(0)}: file not in the scanned repository")
            continue
        if start and not (1 <= int(start) <= int(end) <= line_counts[path]):
            errors.append(f"{m.group(0)}: lines outside 1-{line_counts[path]}")
            continue
        cites.append(m.group(0)[1:-1])
    labeled, inferred = label_inferred(body, line_counts)
    return labeled, sorted(set(cites)), errors, inferred


def _has_cite(text: str, line_counts: dict[str, int]) -> bool:
    return any(m.group(1) in line_counts for m in CITATION.finditer(text))


def _is_separator(row: str) -> bool:
    return "-" in row and set(row) <= set("|-: ")


def _label_row(line: str, line_counts: dict[str, int]) -> tuple[str, int]:
    """Label an uncited table data row after its first |."""
    head, rest = line.split("|", 1)
    if _is_separator(line.strip()) or _has_cite(line, line_counts) or rest.lstrip().startswith(INFERRED):
        return line, 0
    return f"{head}| {INFERRED} {rest.lstrip()}", 1


def label_inferred(body: str, line_counts: dict[str, int]) -> tuple[str, int]:
    """Prefix paragraphs, list items and table data rows that cite nothing with *(inferred)*."""
    out, para, in_fence, in_table, count = [], [], False, False, 0

    def flush():
        nonlocal count
        if para and not _has_cite(" ".join(para), line_counts) and not para[0].startswith(INFERRED):
            para[0] = f"{INFERRED} {para[0]}"
            count += 1
        out.extend(para)
        para.clear()

    for line in body.splitlines():
        s = line.strip()
        table_line = not in_fence and s.startswith("|")
        if s.startswith("```"):
            flush()
            in_fence = not in_fence
            out.append(line)
        elif table_line:
            flush()
            row, n = _label_row(line, line_counts) if in_table else (line, 0)  # first row is the header
            out.append(row)
            count += n
        elif in_fence or not s or s.startswith("#"):
            flush()
            out.append(line)
        elif re.match(r"^\s*([-*+]|\d+\.)\s", line):
            flush()
            m = re.match(r"^(\s*([-*+]|\d+\.)\s)(.*)$", line)
            if _has_cite(line, line_counts) or m.group(3).startswith(INFERRED):
                out.append(line)
            else:
                out.append(f"{m.group(1)}{INFERRED} {m.group(3)}")
                count += 1
        else:
            para.append(line)
        in_table = table_line
    flush()
    return "\n".join(out), count


def line_counts(pack: Path) -> dict[str, int]:
    return {f["path"]: f["lines"] for f in load_json(pack, "codemap.json", {"files": []})["files"]}


def write_doc(pack: Path, doc_id: str, title: str, body: str, writer: dict | None = None) -> dict:
    repo = (load_json(pack, "repo_path.json") or {}).get("path")
    # Agents may paste absolute paths or secrets; neither may reach the pack.
    (body, hits), (title, title_hits) = (redact_text(scrub_paths(t, repo)) for t in (body, title))
    redacted = len(hits) + len(title_hits)
    with jsonio.locked(pack / "manifest.json"):  # no concurrent write_doc loses its manifest entry
        manifest = load_manifest(pack)
        entry = next((d for d in manifest["documents"] if d["id"] == doc_id), None)
        if entry is None:
            return {"ok": False, "citation_errors": [f"unknown document {doc_id!r}"], "inferred_items": 0}
        labeled, cites, errors, inferred = check_citations(body, line_counts(pack))
        if errors:
            return {"ok": False, "citation_errors": errors, "inferred_items": inferred}
        meta = {"id": doc_id, "section": doc_id.split("/")[0], "title": title, "citations": cites,
                "inferred": inferred > 0, "revision": manifest["revision"]["commit"], "status": "written"}
        write_document(pack, meta, f"# {title}\n\n{labeled}")
        entry.update(status="written", citations=sorted({c.split(":")[0] for c in cites}))
        manifest["writer"] = writer or manifest.get("writer") or {"kind": "agent"}
        save_manifest(pack, manifest)
    return {"ok": True, "citation_errors": [], "inferred_items": inferred, "redacted_lines": redacted}


# ---------- scan ----------

def _used(start: float) -> float:
    return round(time.monotonic() - start, 2)


def _redact_files(repo: Path, files: list[str], secret_findings: list[dict]) -> tuple[dict, list[dict]]:
    """Return (redactions {path: [lines]}, builtin findings for lines scanners missed)."""
    flagged: dict[str, set[int]] = {}
    for f in secret_findings:
        if f.get("line"):
            flagged.setdefault(f["path"], set()).update(range(f["line"], (f.get("end_line") or f["line"]) + 1))
    redactions, extra = {}, []
    for path in files:
        text = (repo / path).read_text(encoding="utf-8", errors="replace")
        _, hits = redact_text(text, flagged.get(path))
        if hits:
            redactions[path] = sorted(h["line"] for h in hits)
        for h in hits:
            if h["line"] not in flagged.get(path, set()):
                extra.append({"tool": "builtin", "type": "secret", "severity": "high", "path": path,
                              "line": h["line"], "rule": h["type"], "message": "Possible secret",
                              "fix": "Remove the secret, rotate it, and load it from the environment."})
    return redactions, extra


def _documents(cmap: dict, prof: dict, old: dict | None, changed: set[str], extra: list[str] = ()) -> list[dict]:
    limit = prof["module_pages"]
    modules = [m for m in cmap["modules"] if m["name"] != "(root)"][:limit]
    wanted = MODEL_DOCS + [module_doc_id(m["name"]) for m in modules] + list(extra)  # extra: ragpack.toml pages
    old_docs = {d["id"]: d for d in (old or {}).get("documents", [])}
    stale_modules = {module_doc_id(codemap.module_of(f)) for f in changed}
    docs = [{"id": "tree", "status": "written", "citations": []},
            {"id": "security", "status": "written", "citations": []}]
    for doc_id in wanted:
        prev = old_docs.get(doc_id)
        status = "pending"
        if prev and prev["status"] in ("written", "stale"):
            hit = set(prev.get("citations", [])) & changed or doc_id in stale_modules
            status = "stale" if prev["status"] == "stale" or hit else "written"
        docs.append({"id": doc_id, "status": status, "citations": (prev or {}).get("citations", [])})
    return docs


def brief(doc_id: str, cmap: dict) -> str:
    if not doc_id.startswith("modules/"):
        return BRIEFS[doc_id]
    mod = next((m for m in cmap["modules"] if module_doc_id(m["name"]) == doc_id), None)
    name = mod["name"] if mod else doc_id[8:]
    files = [f["path"] for f in cmap["files"] if codemap.module_of(f["path"]) == name][:30]
    return BRIEFS["module"].format(name=name, files=", ".join(files))


def steered_brief(doc_id: str, cmap: dict, pack: Path) -> str:
    """brief() with ragpack.toml steering: extra pages, focus, owner instructions and output language."""
    from ragpack import steering
    return steering.steered_brief(pack, doc_id, lambda: brief(doc_id, cmap))


def _stage(on_stage, start: float, seconds: float, name: str, skipped: list[dict]) -> bool:
    """Report a stage start; return False when the budget of `seconds` since `start` is spent."""
    if _used(start) >= seconds:
        skipped.append({"check": name, "reason": "profile time budget exceeded"})
        if on_stage:
            on_stage(name, "skipped", _used(start))
        return False
    if on_stage:
        on_stage(name, "running", _used(start))
    return True


def _save_scan(pack: Path, manifest: dict, old: dict | None, cmap: dict, prof: dict, changed: set[str]) -> None:
    """Save under the lock; a document written while the scan ran is kept as written (from the new content)."""
    with jsonio.locked(pack / "manifest.json"):
        latest = load_json(pack, "manifest.json")
        before = {d["id"]: d for d in (old or {}).get("documents", [])}
        during = {d["id"]: d for d in (latest or {}).get("documents", []) if d != before.get(d["id"])}
        manifest["writer"] = (latest or {}).get("writer", {"kind": "none"})
        from ragpack import steering
        pages = steering.page_ids(pack)
        manifest["documents"] = [during.get(d["id"], d) for d in _documents(cmap, prof, latest, changed, pages)]
        save_manifest(pack, manifest)


def scan(repo: Path, profile: str = "standard", out: Path | None = None, on_stage=None) -> dict:
    repo = Path(repo).resolve()
    prof = profiles.get(profile)
    rev = ingest.revision(repo)  # raises ValueError for a non-git folder
    pack = Path(out) if out else pack_dir_for(repo)
    pack.mkdir(parents=True, exist_ok=True)
    # Local only (never written back): lets read_file find the repository.
    jsonio.write_json(pack / "repo_path.json", {"path": str(repo)}, indent=None)
    from ragpack import exports, steering
    steering.snapshot(repo, pack)  # ragpack.toml, redacted, read by briefs and the own model
    old = load_json(pack, "manifest.json")
    start, seconds, skipped = time.monotonic(), prof["budget_seconds"], []

    _stage(on_stage, start, seconds, "list", skipped)
    files, skipped_paths = ingest.list_files(repo, prof)
    hashes = {f: ingest.sha256(repo / f) for f in files}
    old_hashes = (old or {}).get("files", {})
    changed = {f for f in old_hashes.keys() | hashes.keys() if old_hashes.get(f) != hashes.get(f)}

    findings = []
    if _stage(on_stage, start, seconds, "security", skipped):
        listed = set(files) | {s["path"] for s in skipped_paths}
        findings, skipped_checks = _security(repo, prof["checks"], listed, seconds - _used(start))
        skipped += skipped_checks
    if on_stage:  # redaction always runs, whatever the budget: packs must never carry secrets
        on_stage("redact", "running", _used(start))
    redactions, builtin = _redact_files(repo, files, [f for f in findings if f["type"] == "secret"])
    findings = security.number(findings + builtin)

    empty = {"modules": [], "files": []}
    cmap = codemap.build_codemap(repo, files) if _stage(on_stage, start, seconds, "codemap", skipped) else empty
    for name, data in (("codemap.json", cmap), ("findings.json", findings)):
        jsonio.write_json(pack / name, data, indent=1)
    skipped += exports.write_exports(pack, repo, prof["checks"], skipped, seconds - _used(start))  # SARIF, SBOM

    manifest = {
        "pack_format_version": PACK_FORMAT_VERSION, "ragpack_version": __version__,
        "repo": {"name": repo.name, "path_hash": path_hash(repo)}, "revision": rev,
        "profile": profile, "language": steering.language(pack), "created_at": now(),
        "embedding_model": None, "files": hashes, "redactions": redactions, "skipped_checks": skipped,
        "skipped_paths": skipped_paths, "budget": {"seconds": seconds, "used": 0, "exceeded": False},
    }
    _write_fixed_docs(pack, manifest, cmap, findings, skipped)
    _save_scan(pack, manifest, old, cmap, prof, changed)
    if _stage(on_stage, start, seconds, "index", skipped):
        from ragpack import index
        index.build(pack)
    from ragpack import registry
    registry.record(repo, pack, profile, rev["commit"])
    return _finish(pack, start, seconds, on_stage)


def _security(repo: Path, checks: list[str], listed: set[str], seconds: float) -> tuple[list, list]:
    findings, skipped = security.scan(repo, checks, seconds)
    # Scanners walk the whole folder; keep findings in files git lists (ignored files are noise).
    findings = [{**f, "message": scrub_paths(f.get("message", ""), repo)} for f in findings if f["path"] in listed]
    # Tool errors often quote absolute paths; packs must never carry them.
    return findings, [{**s, "reason": scrub_paths(s["reason"], repo)} for s in skipped]


def _write_fixed_docs(pack: Path, manifest: dict, cmap: dict, findings: list, skipped: list) -> None:
    commit = manifest["revision"]["commit"]
    for doc_id, title, body in (("tree", "Folder tree", codemap.render_tree(cmap)),
                                ("security", "Security posture", security.render_security(findings, skipped))):
        _, cites, _, _ = check_citations(body, {f["path"]: f["lines"] for f in cmap["files"]})
        write_document(pack, {"id": doc_id, "section": doc_id, "title": title, "citations": cites,
                              "inferred": False, "revision": commit, "status": "written"},
                       f"# {title}\n\n{body}")


def _finish(pack: Path, start: float, seconds: float, on_stage) -> dict:
    used = _used(start)

    def record_budget(manifest: dict) -> dict:
        manifest["budget"].update(used=used, exceeded=used > seconds)
        return manifest

    jsonio.update_json(pack / "manifest.json", record_budget)
    if on_stage:
        on_stage("done", "ok", used)
    return summary(pack)


def summary(pack: Path) -> dict:
    manifest = load_manifest(pack)
    findings = load_json(pack, "findings.json", [])
    cmap = load_json(pack, "codemap.json", {"modules": [], "files": []})
    todo = [d["id"] for d in manifest["documents"] if d["status"] in ("pending", "stale")]
    from ragpack import steering
    return {
        "pack": str(pack), "revision": manifest["revision"], "profile": manifest["profile"],
        "files": len(manifest["files"]), "skipped_paths": len(manifest["skipped_paths"]),
        "findings": {s: sum(f["severity"] == s for f in findings) for s in security.SEVERITIES},
        "skipped_checks": manifest["skipped_checks"],
        "pending": [{"doc_id": d, "brief": steered_brief(d, cmap, pack)} for d in todo],
        "steering_warnings": steering.warnings(pack),
        "budget": manifest["budget"],
    }


def read_file(pack: Path, path: str, start: int = 1, end: int | None = None) -> str:
    """Redacted, line-numbered text of a scanned file (at most MAX_READ_LINES lines)."""
    manifest = load_manifest(pack)
    if path not in manifest["files"]:
        raise ValueError(f"{path} is not a scanned file of this pack")
    repo = repo_root(pack)
    text = (repo / path).read_text(encoding="utf-8", errors="replace")
    redacted, _ = redact_text(text, set(manifest["redactions"].get(path, [])))
    lines = [line.rstrip("\r\n") for line in lines_of(redacted)]  # "\n" only: scanner line numbers
    end = min(end or len(lines), start + MAX_READ_LINES - 1, len(lines))
    return "\n".join(f"{i}: {lines[i - 1]}" for i in range(max(start, 1), end + 1))


def repo_root(pack: Path) -> Path:
    """The manifest stores no absolute path; the registry file next to packs maps hash to path."""
    reg = load_json(pack, "repo_path.json")
    if not reg:
        raise FileNotFoundError("repository location unknown for this pack; rescan it")
    return Path(reg["path"])
