"""Pack format: manifest, documents with JSON frontmatter, citation checks, and the scan pipeline."""

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path

from ragpack import __version__, codemap, ingest, profiles, security
from ragpack.paths import pack_dir_for, path_hash
from ragpack.redact import redact_text, scrub_paths

PACK_FORMAT_VERSION = "1.0"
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
MAX_READ_LINES = 400


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_manifest(pack: Path) -> dict:
    return json.loads((pack / "manifest.json").read_text(encoding="utf-8"))


def save_manifest(pack: Path, manifest: dict) -> None:
    (pack / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def load_json(pack: Path, name: str, default=None):
    p = pack / name
    return json.loads(p.read_text(encoding="utf-8")) if p.is_file() else default


def doc_path(pack: Path, doc_id: str) -> Path:
    return pack / "docs" / f"{doc_id}.md"


def write_document(pack: Path, meta: dict, body: str) -> None:
    p = doc_path(pack, meta["id"])
    p.parent.mkdir(parents=True, exist_ok=True)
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
            if "/" in path or "." in path:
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


def label_inferred(body: str, line_counts: dict[str, int]) -> tuple[str, int]:
    """Prefix paragraphs and list items that cite nothing with *(inferred)*."""
    out, para, in_fence, count = [], [], False, 0

    def flush():
        nonlocal count
        if para and not _has_cite(" ".join(para), line_counts) and not para[0].startswith("*(inferred)*"):
            para[0] = "*(inferred)* " + para[0]
            count += 1
        out.extend(para)
        para.clear()

    for line in body.splitlines():
        s = line.strip()
        if s.startswith("```"):
            flush()
            in_fence = not in_fence
            out.append(line)
        elif in_fence or not s or s.startswith(("#", "|")):
            flush()
            out.append(line)
        elif re.match(r"^\s*([-*+]|\d+\.)\s", line):
            flush()
            m = re.match(r"^(\s*([-*+]|\d+\.)\s)(.*)$", line)
            if _has_cite(line, line_counts) or m.group(3).startswith("*(inferred)*"):
                out.append(line)
            else:
                out.append(f"{m.group(1)}*(inferred)* {m.group(3)}")
                count += 1
        else:
            para.append(line)
    flush()
    return "\n".join(out), count


def line_counts(pack: Path) -> dict[str, int]:
    return {f["path"]: f["lines"] for f in load_json(pack, "codemap.json", {"files": []})["files"]}


def write_doc(pack: Path, doc_id: str, title: str, body: str, writer: dict | None = None) -> dict:
    manifest = load_manifest(pack)
    entry = next((d for d in manifest["documents"] if d["id"] == doc_id), None)
    if entry is None:
        return {"ok": False, "citation_errors": [f"unknown document {doc_id!r}"], "inferred_items": 0}
    repo = (load_json(pack, "repo_path.json") or {}).get("path")
    body, title = scrub_paths(body, repo), scrub_paths(title, repo)  # agents may paste absolute paths
    labeled, cites, errors, inferred = check_citations(body, line_counts(pack))
    if errors:
        return {"ok": False, "citation_errors": errors, "inferred_items": inferred}
    meta = {"id": doc_id, "section": doc_id.split("/")[0], "title": title, "citations": cites,
            "inferred": inferred > 0, "revision": manifest["revision"]["commit"], "status": "written"}
    write_document(pack, meta, f"# {title}\n\n{labeled}")
    entry.update(status="written", citations=sorted({c.split(":")[0] for c in cites}))
    manifest["writer"] = writer or manifest.get("writer") or {"kind": "agent"}
    save_manifest(pack, manifest)
    return {"ok": True, "citation_errors": [], "inferred_items": inferred}


# ---------- scan ----------

class Budget:
    def __init__(self, seconds: float):
        self.seconds, self.start = seconds, time.monotonic()

    @property
    def used(self) -> float:
        return round(time.monotonic() - self.start, 2)

    @property
    def remaining(self) -> float:
        return self.seconds - self.used


def _redact_files(repo: Path, files: list[str], secret_findings: list[dict]) -> tuple[dict, list[dict]]:
    """Return (redactions {path: [lines]}, builtin findings for lines scanners missed)."""
    flagged: dict[str, set[int]] = {}
    for f in secret_findings:
        if f.get("line"):
            flagged.setdefault(f["path"], set()).add(f["line"])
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


def _documents(cmap: dict, prof: dict, old: dict | None, changed: set[str]) -> list[dict]:
    limit = prof["module_pages"]
    modules = [m for m in cmap["modules"] if m["name"] != "(root)"][:limit]
    wanted = MODEL_DOCS + [module_doc_id(m["name"]) for m in modules]
    old_docs = {d["id"]: d for d in (old or {}).get("documents", [])}
    docs = [{"id": "tree", "status": "written", "citations": []},
            {"id": "security", "status": "written", "citations": []}]
    for doc_id in wanted:
        prev = old_docs.get(doc_id)
        status = "pending"
        if prev and prev["status"] in ("written", "stale"):
            status = "stale" if prev["status"] == "stale" or set(prev.get("citations", [])) & changed else "written"
        docs.append({"id": doc_id, "status": status, "citations": (prev or {}).get("citations", [])})
    return docs


def brief(doc_id: str, cmap: dict) -> str:
    if not doc_id.startswith("modules/"):
        return BRIEFS[doc_id]
    mod = next((m for m in cmap["modules"] if module_doc_id(m["name"]) == doc_id), None)
    name = mod["name"] if mod else doc_id[8:]
    files = [f["path"] for f in cmap["files"] if codemap.module_of(f["path"]) == name][:30]
    return BRIEFS["module"].format(name=name, files=", ".join(files))


def _stage(on_stage, budget: Budget, name: str, skipped: list[dict]) -> bool:
    """Report a stage start; return False when the budget is spent."""
    if budget.remaining <= 0:
        skipped.append({"check": name, "reason": "profile time budget exceeded"})
        if on_stage:
            on_stage(name, "skipped", budget.used)
        return False
    if on_stage:
        on_stage(name, "running", budget.used)
    return True


def scan(repo: Path, profile: str = "standard", out: Path | None = None, on_stage=None) -> dict:
    repo = Path(repo).resolve()
    prof = profiles.get(profile)
    rev = ingest.revision(repo)  # raises ValueError for a non-git folder
    pack = Path(out) if out else pack_dir_for(repo)
    pack.mkdir(parents=True, exist_ok=True)
    # Local only (never written back): lets read_file find the repository.
    (pack / "repo_path.json").write_text(json.dumps({"path": str(repo)}), encoding="utf-8")
    old = load_json(pack, "manifest.json")
    budget, skipped = Budget(prof["budget_seconds"]), []

    _stage(on_stage, budget, "list", skipped)
    files, skipped_paths = ingest.list_files(repo, prof)
    hashes = {f: ingest.sha256(repo / f) for f in files}
    changed = {f for f, h in (old or {}).get("files", {}).items() if hashes.get(f) != h}

    findings = []
    if _stage(on_stage, budget, "security", skipped):
        findings, skipped_checks = security.scan(repo, prof["checks"], budget.remaining)
        skipped += skipped_checks
        # Scanners walk the whole folder; keep findings in files git lists (ignored files are noise).
        listed = set(files) | {s["path"] for s in skipped_paths}
        findings = [{**f, "message": scrub_paths(f.get("message", ""), repo)}
                    for f in findings if f["path"] in listed]
        # Tool errors often quote absolute paths; packs must never carry them.
        skipped = [{**s, "reason": scrub_paths(s["reason"], repo)} for s in skipped]
    if on_stage:  # redaction always runs, whatever the budget: packs must never carry secrets
        on_stage("redact", "running", budget.used)
    redactions, builtin = _redact_files(repo, files, [f for f in findings if f["type"] == "secret"])
    findings = security.number(findings + builtin)

    cmap = {"modules": [], "files": []}
    if _stage(on_stage, budget, "codemap", skipped):
        cmap = codemap.build_codemap(repo, files)
    (pack / "codemap.json").write_text(json.dumps(cmap, indent=1), encoding="utf-8")
    (pack / "findings.json").write_text(json.dumps(findings, indent=1), encoding="utf-8")

    manifest = {
        "pack_format_version": PACK_FORMAT_VERSION, "ragpack_version": __version__,
        "repo": {"name": repo.name, "path_hash": path_hash(repo)}, "revision": rev,
        "profile": profile, "language": "en", "created_at": now(),
        "writer": (old or {}).get("writer", {"kind": "none"}), "embedding_model": None,
        "files": hashes, "redactions": redactions, "skipped_checks": skipped,
        "skipped_paths": skipped_paths, "documents": _documents(cmap, prof, old, changed),
        "budget": {"seconds": prof["budget_seconds"], "used": 0, "exceeded": False},
    }
    _write_fixed_docs(pack, manifest, cmap, findings, skipped)
    save_manifest(pack, manifest)
    if _stage(on_stage, budget, "index", skipped):
        from ragpack import index
        index.build(pack)
    from ragpack import registry
    registry.record(repo, pack, profile, rev["commit"])
    return _finish(pack, budget, on_stage)


def _write_fixed_docs(pack: Path, manifest: dict, cmap: dict, findings: list, skipped: list) -> None:
    commit = manifest["revision"]["commit"]
    for doc_id, title, body in (("tree", "Folder tree", codemap.render_tree(cmap)),
                                ("security", "Security posture", security.render_security(findings, skipped))):
        _, cites, _, _ = check_citations(body, {f["path"]: f["lines"] for f in cmap["files"]})
        write_document(pack, {"id": doc_id, "section": doc_id, "title": title, "citations": cites,
                              "inferred": False, "revision": commit, "status": "written"},
                       f"# {title}\n\n{body}")


def _finish(pack: Path, budget: Budget, on_stage) -> dict:
    manifest = load_manifest(pack)
    manifest["budget"].update(used=budget.used, exceeded=budget.remaining < 0)
    save_manifest(pack, manifest)
    if on_stage:
        on_stage("done", "ok", budget.used)
    return summary(pack)


def summary(pack: Path) -> dict:
    manifest = load_manifest(pack)
    findings = load_json(pack, "findings.json", [])
    cmap = load_json(pack, "codemap.json", {"modules": [], "files": []})
    todo = [d["id"] for d in manifest["documents"] if d["status"] in ("pending", "stale")]
    return {
        "pack": str(pack), "revision": manifest["revision"], "profile": manifest["profile"],
        "files": len(manifest["files"]), "skipped_paths": len(manifest["skipped_paths"]),
        "findings": {s: sum(f["severity"] == s for f in findings) for s in security.SEVERITIES},
        "skipped_checks": manifest["skipped_checks"],
        "pending": [{"doc_id": d, "brief": brief(d, cmap)} for d in todo],
        "budget": manifest["budget"],
    }


def read_file(pack: Path, path: str, start: int = 1, end: int | None = None) -> str:
    """Redacted, line-numbered text of a scanned file (at most MAX_READ_LINES lines)."""
    manifest = load_manifest(pack)
    if path not in manifest["files"]:
        raise ValueError(f"{path} is not a scanned file of this pack")
    repo = _repo_root(pack, manifest)
    text = (repo / path).read_text(encoding="utf-8", errors="replace")
    redacted, _ = redact_text(text, set(manifest["redactions"].get(path, [])))
    lines = redacted.splitlines()
    end = min(end or len(lines), start + MAX_READ_LINES - 1, len(lines))
    return "\n".join(f"{i}: {lines[i - 1]}" for i in range(max(start, 1), end + 1))


def _repo_root(pack: Path, manifest: dict) -> Path:
    """The manifest stores no absolute path; the registry file next to packs maps hash to path."""
    reg = load_json(pack, "repo_path.json")
    if not reg:
        raise FileNotFoundError("repository location unknown for this pack; rescan it")
    return Path(reg["path"])
