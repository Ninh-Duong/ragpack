"""Pack format: manifest, documents with JSON frontmatter, citation checks, and the scan pipeline."""

import contextlib
import hashlib
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from ragpack import __version__, codemap, ingest, jsonio, profiles, security
from ragpack.paths import pack_dir_for, path_hash
from ragpack.progress import Progress
from ragpack.redact import clean, lines_of, mask_personal, redact_text, scrub_paths

PACK_FORMAT_VERSION = "1.7"  # raise it when the rules in redact.py change: a full scan applies them everywhere
SCAN_DOCS = ("tree", "security")  # written by the scan, not by an agent
MODEL_DOCS = ["overview", "concepts", "architecture", "usage", "ops", "conventions"]  # in reading order
BRIEFS = {
    "overview": "What the repository does, who it is for, its main features and tech stack. "
                "Build on the module documents that are written. Cite the README and entry points.",
    "architecture": "Components, how they interact, data flow and entry points. "
                    "Build on the module documents that are written. Include at least one Mermaid diagram. "
                    "Use get_codemap.",
    "usage": "How to use it: commands, public APIs, configuration options, examples. Cite the source.",
    "ops": "Install, configure (environment variables, config files), run, test, build and deploy. "
           "Cite build files, scripts and CI configuration.",
    "conventions": "What someone has to know before changing the code, in three sections: \"## Commands\" (build, test, "
                   "lint, as they are typed), \"## Conventions\" (rules the code and its settings follow) and "
                   "\"## Avoid\" (what breaks things or is not allowed here, and why). Short list items, each cited.",
    "module": "Purpose of module {name}, its main files and symbols, how other modules use it. "
              "Include a Mermaid diagram. Files: {files}",
}
# A path with spaces counts only when it ends like a file: brackets around words are prose.
CITATION = re.compile(r"\[([^\[\]\s:]+|[^\[\]\s:][^\[\]\n:]*\.[A-Za-z]\w*)(?::(\d+)(?:-(\d+))?)?\](?!\()")
FILE_EXTENSION = re.compile(r"\.[A-Za-z][A-Za-z0-9]*$")
MERMAID = re.compile(r"^[ \t]*```[ \t]*mermaid[ \t\r]*$.*?(?:^[ \t]*```|\Z)", re.I | re.M | re.S)
INFERRED = "*(inferred)*"
MAX_READ_LINES = 400
BUSY = "another run is already working on this pack; wait for it or cancel it"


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


@contextlib.contextmanager
def run_lock(pack: Path):
    """Hold the pack for one scan or write run; ValueError at once when another run has it. Not re-entrant."""
    with contextlib.ExitStack() as held:
        try:
            held.enter_context(jsonio.locked(pack / "write-run", timeout=0))
        except jsonio.LockedError:
            raise ValueError(BUSY) from None
        yield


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


def write_stage(doc_id: str) -> int:
    """Documents are written bottom-up: concepts, then modules, then the ones that sum them up."""
    return 0 if doc_id == "concepts" else 1 if doc_id.startswith("modules/") else 2


def module_doc_id(name: str) -> str:
    return "modules/" + (re.sub(r"[^\w.-]+", "-", name).strip("-") or "root")


# ---------- citations ----------

def without_diagrams(body: str) -> str:
    """The body without its Mermaid blocks: a node label such as A["scripts/run.ps1"] is not a citation."""
    return MERMAID.sub("", body)


def check_citations(body: str, line_counts: dict[str, int]) -> tuple[str, list[str], list[str], int]:
    """Return (body with inferred labels, citations, errors, inferred item count)."""
    cites, errors = [], []
    for m in CITATION.finditer(without_diagrams(body)):
        path, start, end = m.group(1), m.group(2), m.group(3) or m.group(2)
        if path not in line_counts:
            if (start or " " not in path) and ("/" in path or FILE_EXTENSION.search(path)):  # not [3.11]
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
        elif in_fence or not s or s.startswith("#") or re.fullmatch(r"-{3,}|\*{3,}|_{3,}", s):  # a rule says nothing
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
    """Save a pending document after citation and Mermaid checks; store range anchors; warn on weak support.
    The body of `concepts` is JSON (see its brief) and becomes Markdown here."""
    from ragpack import freshness, validate
    repo = (load_json(pack, "repo_path.json") or {}).get("path")
    if doc_id == "concepts":
        from ragpack import concepts
        try:
            body = concepts.render(concepts.build(body, load_json(pack, "codemap.json")))
        except ValueError as e:
            return {"ok": False, "citation_errors": [clean(scrub_paths(str(e), repo))], "inferred_items": 0}
    # Agents may paste absolute paths or secrets; neither may reach the pack.
    (body, hits), (title, title_hits) = (redact_text(scrub_paths(t, repo)) for t in (body, title))
    redacted = len(hits) + len(title_hits)
    body, title = mask_personal(body), mask_personal(title)
    with jsonio.locked(pack / "manifest.json"):  # no concurrent write_doc loses its manifest entry
        manifest = load_manifest(pack)
        entry = next((d for d in manifest["documents"] if d["id"] == doc_id), None)
        if entry is None:
            return {"ok": False, "citation_errors": [f"unknown document {doc_id!r}"], "inferred_items": 0}
        files = line_counts(pack)
        labeled, cites, errors, inferred = check_citations(body, files)
        diagram_errors, diagram_warnings = validate.mermaid(body, files)
        if errors or diagram_errors:
            return {"ok": False, "citation_errors": errors + diagram_errors, "inferred_items": inferred,
                    "diagram_errors": diagram_errors}
        cited = freshness.cited_lines(pack, manifest, {freshness.parse(c)[0] for c in cites})
        meta = {"id": doc_id, "section": doc_id.split("/")[0], "title": title, "citations": cites,
                "inferred": inferred > 0, "revision": manifest["revision"]["commit"], "status": "written",
                "writer": writer or {"kind": "agent"}}
        _store(pack, manifest, entry, meta, f"# {title}\n\n{labeled}",
               None if cited is None else freshness.anchors_for(cites, cited))
        latest = {k: v for k, v in (writer or {}).items() if k != "tokens"}  # tokens belong to one document
        manifest["writer"] = latest or manifest.get("writer") or {"kind": "agent"}
        save_manifest(pack, manifest)
    return {"ok": True, "citation_errors": [], "inferred_items": inferred, "redacted_lines": redacted,
            "diagram_errors": [], "diagram_warnings": diagram_warnings,
            "support_warnings": validate.support(body, cited or {})}


def _store(pack: Path, manifest: dict, entry: dict, meta: dict, body: str, anchors: dict | None) -> None:
    """Save the document and its manifest entry; anchors (format 1.3) are left out when the repository is gone."""
    from ragpack import freshness
    entry.pop("stale_citations", None)
    entry.pop("anchors", None)
    if anchors is not None:
        meta["anchors"] = entry["anchors"] = anchors
    write_document(pack, meta, body)
    entry.update(status="written", writer=meta["writer"],
                 citations=sorted({freshness.parse(c)[0] for c in meta["citations"]}))


# ---------- scan ----------

def _used(start: float) -> float:
    return round(time.monotonic() - start, 2)


class _FilePass:
    """The one read of each file (FR-001): sha256, built-in redaction hits, line count and code-map entry.

    An entry is reused from the previous scan when the file's sha256 is unchanged and the previous pack has
    the same format and ragpack version; once the deadline passes, symbols are no longer parsed (the entry
    says `parsed: false` and the next scan parses it). Text is kept only for files in `watch` (files cited by range
    anchors, feature 007) that changed, or that hold hidden lines and come from another format, so memory stays flat.
    """

    def __init__(self, old: dict | None, old_cmap: dict, deadline: float, watch: set[str] = frozenset()):
        same = bool(old) and (old.get("pack_format_version"), old.get("ragpack_version")) == (PACK_FORMAT_VERSION,
                                                                                            __version__)
        self.old_hashes = old["files"] if same else {}
        self.old_entries = {e["path"]: e for e in old_cmap["files"]} if same else {}
        self.deadline, self.watch, self.previous = deadline, watch, (old or {}).get("files", {})
        self.other_format = bool(old) and old.get("pack_format_version") != PACK_FORMAT_VERSION
        self.hidden = (old or {}).get("redactions", {})
        self.hashes, self.hits, self.lines, self.entries, self.texts, self.same_texts = {}, {}, {}, [], {}, {}
        self.parsed = self.reused = self.unparsed = 0

    def __call__(self, path: str, data: bytes) -> None:
        digest = hashlib.sha256(data).hexdigest()
        text = ingest.decode(data)
        self.hashes[path] = digest
        if path in self.watch and self.previous.get(path) != digest:
            self.texts[path] = text
        hits = redact_text(text)[1]
        if hits:
            self.hits[path] = hits
        if self.other_format and path in self.watch and path not in self.texts and (hits or path in self.hidden):
            self.same_texts[path] = text
        entry = self.old_entries.get(path)
        if entry and self.old_hashes.get(path) == digest and entry.get("parsed", True):
            self.reused += 1
        else:
            parse = time.monotonic() < self.deadline
            entry = codemap.entry_from_text(path, text, parse)
            self.parsed += parse
            self.unparsed += not parse
        self.entries.append(entry)
        self.lines[path] = entry["lines"]

    def skipped(self) -> list[dict]:
        return [{"check": "codemap-symbols", "reason": f"profile time budget exceeded; {self.unparsed} files not parsed"}
                ] if self.unparsed else []


def _merge_redactions(hits: dict, lines: dict, secret_findings: list[dict]) -> tuple[dict, list[dict]]:
    """Return (redactions {path: [lines]}, builtin findings for lines scanners missed), without re-reading files:
    redacted lines are the built-in hits plus every scanner-flagged line inside the file."""
    flagged: dict[str, set[int]] = {}
    for f in secret_findings:
        if f.get("line"):
            flagged.setdefault(f["path"], set()).update(range(f["line"], (f.get("end_line") or f["line"]) + 1))
    redactions, extra = {}, []
    for path, count in lines.items():
        own, marked = hits.get(path, []), flagged.get(path, set())
        lines_out = {h["line"] for h in own} | {i for i in marked if 1 <= i <= count}
        if lines_out:
            redactions[path] = sorted(lines_out)
        extra += [{"tool": "builtin", "type": "secret", "severity": "high", "path": path, "line": h["line"],
                   "rule": h["type"], "message": "Possible secret",
                   "fix": "Remove the secret, rotate it, and load it from the environment."}
                  for h in own if h["line"] not in marked]
    return redactions, extra


def _carry(prev: dict, changed: set[str], results: dict, module_hit: bool) -> dict:
    """Status of a written or stale document after a rescan: stale only when cited content changed (feature 007)."""
    from ragpack import freshness
    cites = freshness.stale_citations(prev, changed, results)
    if prev["status"] == "stale":
        cites = sorted(set(prev.get("stale_citations", [])) | set(cites))
    stale = prev["status"] == "stale" or bool(cites) or module_hit
    out = {"status": "stale" if stale else "written", **{k: prev[k] for k in ("anchors", "writer") if k in prev}}
    return {**out, "stale_citations": cites} if stale and cites else out


def _documents(cmap: dict, prof: dict, old: dict | None, changed: set[str], extra: list[str] = (),
               results: dict | None = None) -> list[dict]:
    limit = prof["module_pages"]
    modules = [m for m in cmap["modules"] if m["name"] != "(root)"][:limit]
    wanted = MODEL_DOCS + [module_doc_id(m["name"]) for m in modules] + list(extra)  # extra: ragpack.toml pages
    old_docs = {d["id"]: d for d in (old or {}).get("documents", [])}
    stale_modules = {module_doc_id(codemap.module_of(f, codemap.module_names(cmap))) for f in changed}
    docs = [{"id": "tree", "status": "written", "citations": []},
            {"id": "security", "status": "written", "citations": []}]
    for doc_id in wanted:
        prev = old_docs.get(doc_id)
        entry = {"id": doc_id, "status": "pending", "citations": (prev or {}).get("citations", [])}
        if prev and prev["status"] in ("written", "stale"):
            entry.update(_carry(prev, changed, results or {}, doc_id in stale_modules))
        docs.append(entry)
    return docs


def brief(doc_id: str, cmap: dict) -> str:
    if doc_id == "concepts":
        from ragpack import concepts
        return concepts.brief(cmap)
    if not doc_id.startswith("modules/"):
        return BRIEFS[doc_id]
    mod = next((m for m in cmap["modules"] if module_doc_id(m["name"]) == doc_id), None)
    name = mod["name"] if mod else doc_id[8:]
    names = codemap.module_names(cmap)
    files = [f["path"] for f in cmap["files"] if codemap.module_of(f["path"], names) == name][:30]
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


def _save_scan(pack: Path, manifest: dict, old: dict | None, cmap: dict, prof: dict, changed: set[str],
               results: dict, renewals: dict) -> None:
    """Save under the lock; a document written while the scan ran is kept as written (from the new content).
    Other documents get per-range staleness and their moved citations re-anchored (`results`, feature 007), or
    new hashes for the same lines when the redaction rules changed (`renewals`, feature 010)."""
    from ragpack import freshness, steering
    with jsonio.locked(pack / "manifest.json"):
        latest = load_json(pack, "manifest.json")
        before = {d["id"]: d for d in (old or {}).get("documents", [])}
        during = {d["id"]: d for d in (latest or {}).get("documents", []) if d != before.get(d["id"])}
        manifest["writer"] = (latest or {}).get("writer", {"kind": "none"})
        docs = _documents(cmap, prof, latest, changed, steering.page_ids(pack), results)
        for d in docs:
            if d["id"] in during:
                continue
            if moved := freshness.moves(d, results):
                freshness.apply_moves(pack, d, moved)
            if fresh := freshness.renewed(d, renewals):
                freshness.apply_hashes(pack, d, fresh)
        manifest["documents"] = [during.get(d["id"], d) for d in docs]
        save_manifest(pack, manifest)


def scan(repo: Path, profile: str = "standard", out: Path | None = None, on_stage=None,
         progress: Progress | None = None) -> dict:
    """Scan a repository into its pack; refused while another run works on the pack."""
    start = time.monotonic()  # the budget covers the whole call
    repo = Path(repo).resolve()
    profiles.get(profile)
    rev = ingest.revision(repo)  # raises ValueError for a non-git folder, before anything is created
    pack = Path(out) if out else pack_dir_for(repo)
    with run_lock(pack):
        return _scan(repo, pack, profile, rev, start, on_stage, progress or Progress())


def _scan(repo: Path, pack: Path, profile: str, rev: dict, start: float, on_stage, progress: Progress) -> dict:
    prof = profiles.get(profile)
    progress.check_count = len(prof["checks"])
    # Local only (never written back): lets read_file find the repository.
    jsonio.write_json(pack / "repo_path.json", {"path": str(repo)}, indent=None)
    from ragpack import exports, index, steering
    steering.snapshot(repo, pack)  # ragpack.toml, redacted, read by briefs and the own model
    old = load_json(pack, "manifest.json")
    seconds, skipped = prof["budget_seconds"], []

    index.preload()
    clock = (start, seconds, skipped, on_stage)
    files_pass, skipped_paths, findings, osv = _scan_files(repo, pack, prof, old, clock, progress)
    old_hashes = (old or {}).get("files", {})
    hashes = files_pass.hashes
    changed = {f for f in old_hashes.keys() | hashes.keys() if old_hashes.get(f) != hashes.get(f)}
    if on_stage:  # stage names keep their order for progress displays; parsing stopped at the deadline
        on_stage("codemap", "running", _used(start))
    redactions, builtin = _merge_redactions(files_pass.hits, files_pass.lines,
                                            [f for f in findings if f["type"] == "secret"])
    findings = security.number(security.mark_tests(findings + builtin))
    from ragpack import freshness
    results, renewals = freshness.compare(old, files_pass, redactions)
    cmap = codemap.assemble(files_pass.entries)
    if osv["packages"] is not None and "osv_key" in (old or {}):  # if this scan is cut off, its files fit no old key
        jsonio.update_json(pack / "manifest.json", lambda m: {k: v for k, v in m.items() if k != "osv_key"})
    for name, data in (("codemap.json", cmap), ("findings.json", findings)):
        jsonio.write_json(pack / name, data, indent=1)
    skipped += exports.write_exports(pack, repo, prof["checks"], skipped, osv["packages"])  # SARIF, SBOM

    manifest = {
        "pack_format_version": PACK_FORMAT_VERSION, "ragpack_version": __version__,
        "repo": {"name": repo.name, "path_hash": path_hash(repo)}, "revision": rev,
        "profile": profile, "language": steering.language(pack), "created_at": now(),
        "embedding_model": (old or {}).get("embedding_model"), "files": hashes, "redactions": redactions,
        "skipped_checks": list(skipped), "skipped_paths": skipped_paths,
        "budget": {"seconds": seconds, "used": 0, "exceeded": False},
        "incremental": {"files_parsed": files_pass.parsed, "files_reused": files_pass.reused,
                        "chunks_embedded": 0, "chunks_reused": 0},
        **({"osv_key": osv["key"]} if osv["key"] else {}),
    }
    _write_fixed_docs(pack, manifest, cmap, findings, skipped)
    _save_scan(pack, manifest, old, cmap, prof, changed, results, renewals)
    indexed = _stage(on_stage, start, seconds, "index", skipped)
    if indexed:
        index.build(pack, start + seconds, lambda done, total: progress.scan("vectors", "running", done, total))
    progress.scan("vectors", "ok" if indexed else "skipped")
    from ragpack import registry
    registry.record(repo, pack, profile, rev["commit"])
    return _finish(pack, start, seconds, on_stage, skipped)


def _scan_files(repo: Path, pack: Path, prof: dict, old: dict | None, clock: tuple, progress: Progress) -> tuple:
    """Run the scanners on a background thread while the one file pass runs; both share the deadline.

    Returns (file pass, skipped paths, findings in files git lists, osv-scanner result)."""
    start, seconds, skipped, on_stage = clock
    _stage(on_stage, start, seconds, "list", skipped)
    with ThreadPoolExecutor(max_workers=1) as pool:
        sec = (pool.submit(_security, repo, prof["checks"], seconds - _used(start), pack, old, progress)
               if _stage(on_stage, start, seconds, "security", skipped) else None)
        for check in () if sec else prof["checks"]:
            progress.scan(check, "skipped")
        if on_stage:  # the file pass redacts and parses; redaction always runs, whatever the budget
            on_stage("redact", "running", _used(start))
        from ragpack import freshness
        files_pass = _FilePass(old, load_json(pack, "codemap.json", {"modules": [], "files": []}), start + seconds,
                               freshness.watched(old))
        files, skipped_paths = ingest.list_files(repo, prof, files_pass, pack, progress)
        findings, skipped_checks, osv = sec.result() if sec else ([], [], {"key": None, "packages": []})
    # Scanners walk the folder; keep findings in files git lists (ignored files are noise).
    listed = set(files) | {s["path"] for s in skipped_paths}
    skipped += skipped_checks + files_pass.skipped()
    return files_pass, skipped_paths, [f for f in findings if f["path"] in listed], osv


def _security(repo: Path, checks: list[str], seconds: float, pack: Path, old: dict | None,
              progress: Progress) -> tuple[list, list, dict]:
    """(findings, skipped checks, osv-scanner result: `key` to compare next time, `packages` or None when reused).

    osv-scanner loads its whole database on every start, so its last result is kept while its key is the same."""
    from ragpack.exports import NO_COMPONENTS
    end, extra, kept = time.monotonic() + seconds, {}, []
    osv = {"key": None, "packages": []}
    if "osv-scanner" in checks:
        with contextlib.suppress(OSError):  # a file that cannot be read now: run
            osv["key"] = security.osv_key(repo)
        no_packages = {"check": "sbom", "reason": NO_COMPONENTS} in (old or {}).get("skipped_checks", [])
        complete = no_packages or (pack / "sbom.cdx.json").is_file()
        if osv["key"] and osv["key"] == (old or {}).get("osv_key") and complete:
            kept = [{k: v for k, v in f.items() if k != "id"} for f in load_json(pack, "findings.json", [])
                    if f["tool"] == "osv-scanner"]
            checks, osv["packages"] = [c for c in checks if c != "osv-scanner"], None
            progress.scan("osv-scanner", "reused")
        else:
            extra = {"packages": osv["packages"]}
    findings, skipped = security.scan(repo, checks, end - time.monotonic(), ignored=ingest.ignored_dirs(repo),
                                      progress=progress, **extra)
    if any(s["check"] == "osv-scanner" for s in skipped):
        osv["key"] = None  # a failed run is not a result to keep
    findings += kept
    findings = [{**f, "message": scrub_paths(f.get("message", ""), repo)} for f in findings]
    # Tool errors often quote absolute paths; packs must never carry them.
    return findings, [{**s, "reason": scrub_paths(s["reason"], repo)} for s in skipped], osv


def _write_fixed_docs(pack: Path, manifest: dict, cmap: dict, findings: list, skipped: list) -> None:
    commit = manifest["revision"]["commit"]
    for doc_id, title, body in (("tree", "Folder tree", codemap.render_tree(cmap)),
                                ("security", "Security posture", security.render_security(findings, skipped))):
        _, cites, _, _ = check_citations(body, {f["path"]: f["lines"] for f in cmap["files"]})
        write_document(pack, {"id": doc_id, "section": doc_id, "title": title, "citations": cites,
                              "inferred": False, "revision": commit, "status": "written"},
                       f"# {title}\n\n{body}")


def _finish(pack: Path, start: float, seconds: float, on_stage, skipped: list[dict]) -> dict:
    used = _used(start)

    def record_budget(manifest: dict) -> dict:
        manifest["budget"].update(used=used, exceeded=used > seconds)
        manifest["skipped_checks"] += [s for s in skipped if s not in manifest["skipped_checks"]]  # e.g. index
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
    todo.sort(key=write_stage)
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
    text = ingest.decode((repo / path).read_bytes())
    redacted, _ = redact_text(text, set(manifest["redactions"].get(path, [])))
    lines = [line.rstrip("\r\n") for line in lines_of(mask_personal(redacted))]  # "\n" only: scanner line numbers
    end = min(end or len(lines), start + MAX_READ_LINES - 1, len(lines))
    return "\n".join(f"{i}: {lines[i - 1]}" for i in range(max(start, 1), end + 1))


def repo_root(pack: Path) -> Path:
    """The manifest stores no absolute path; the registry file next to packs maps hash to path."""
    reg = load_json(pack, "repo_path.json")
    if not reg:
        raise FileNotFoundError("repository location unknown for this pack; rescan it")
    return Path(reg["path"])
