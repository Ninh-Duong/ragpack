"""Freshness per cited line range: anchors (short hashes of cited lines), re-anchoring and `ragpack check`.

Hashes are computed from the secret-redacted text (the text `read_file` returns), so no value derived from a
secret is stored. A whole-file citation has a `null` anchor and keeps file-level freshness.
"""

import hashlib
import re
from pathlib import Path

from ragpack import codemap
from ragpack import pack as pk
from ragpack.redact import former_kind, redact_text

RANGE = re.compile(r"^(.+):(\d+)(?:-(\d+))?$")


def decode(data: bytes) -> str:
    """Text as the scan sees it: UTF-8 with replacement, line endings normalised to \\n."""
    return data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")


def redacted_lines(text: str, flagged=None) -> list[str]:
    lines = redact_text(text, set(flagged or ()))[0].split("\n")
    return lines[:-1] if lines and lines[-1] == "" else lines


def range_hash(lines: list[str]) -> str:
    norm = "\n".join(" ".join(line.split()) for line in lines)
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()[:16]


def parse(cite: str) -> tuple[str, int | None, int | None]:
    """(path, start, end) of a citation; start and end are None for a whole-file citation."""
    m = RANGE.match(cite)
    if not m:
        return cite, None, None
    start = int(m.group(2))
    return m.group(1), start, int(m.group(3) or start)


def _moved(cite: str, start: int) -> str:
    path, old, end = parse(cite)
    return f"{path}:{start}" if "-" not in cite.rsplit(":", 1)[1] else f"{path}:{start}-{start + end - old}"


def cited_lines(pack: Path, manifest: dict, paths) -> dict[str, list[str]] | None:
    """Redacted lines of each cited scanned file, read once; None when the repository is not reachable."""
    try:
        repo = pk.repo_root(pack)
    except FileNotFoundError:
        return None
    out = {}
    for path in sorted(set(paths) & manifest["files"].keys()):
        try:
            out[path] = redacted_lines(decode((repo / path).read_bytes()), manifest["redactions"].get(path))
        except OSError:
            continue
    return out


def anchors_for(cites: list[str], lines: dict[str, list[str]]) -> dict[str, str | None]:
    """{citation: hash} for ranged citations of readable files; None (file-level) otherwise."""
    out = {}
    for cite in cites:
        path, start, end = parse(cite)
        text = lines.get(path)
        ok = start is not None and text is not None and end <= len(text)
        out[cite] = range_hash(text[start - 1:end]) if ok else None
    return out


def find_range(lines: list[str], size: int, digest: str, near: int) -> int | None:
    """Start line of the `size` lines whose hash is `digest`, nearest to `near`; None when absent."""
    hits = [s for s in range(1, len(lines) - size + 2) if range_hash(lines[s - 1:s - 1 + size]) == digest]
    return min(hits, key=lambda s: (abs(s - near), s)) if hits else None


def locate(lines: list[str], cite: str, digest: str, search: bool = True) -> str:
    """"same" when the content is still at its lines, the moved citation when found elsewhere, else "changed".
    Without `search` other lines are not looked at."""
    _, start, end = parse(cite)
    if end <= len(lines) and range_hash(lines[start - 1:end]) == digest:
        return "same"
    if not search:
        return "changed"
    new = find_range(lines, end - start + 1, digest, start)
    return "changed" if new is None else _moved(cite, new)


def watched(manifest: dict | None) -> set[str]:
    """Files cited by range anchors of the documents of a manifest."""
    return {parse(c)[0] for d in (manifest or {}).get("documents", []) for c, h in (d.get("anchors") or {}).items()
            if h}


def other_format(manifest: dict) -> bool:
    """The pack was scanned with other redaction rules, so its hashes can cover lines that are no longer hidden."""
    return manifest.get("pack_format_version") != pk.PACK_FORMAT_VERSION


def _covers(cite: str, lines: list[int] | None) -> bool:
    _, start, end = parse(cite)
    return start is not None and any(start <= n <= end for n in lines or ())


def compare(old: dict | None, files_pass, redactions: dict) -> tuple[dict, dict]:
    """Anchors of the previous pack against the new scan: (check_anchors for changed files, renew_hashes)."""
    if not old:
        return {}, {}
    hidden = old.get("redactions", {}) if other_format(old) else {}
    entries = old.get("documents", [])
    return (check_anchors(entries, files_pass.texts, redactions, set(files_pass.hashes), hidden),
            renew_hashes(entries, files_pass.same_texts, hidden, redactions))


def former_lines(text: str, hidden: list[int]) -> list[list[str]]:
    """The two forms a pack of an older format can have hashed: hidden by the rules of its scan, and by today's rules
    for a document written into it later."""
    kinds = {h["line"]: h["type"] for h in redact_text(text)[1] if h["type"] == "private-key"}
    lines = redacted_lines(text, hidden)
    for n, line in enumerate(text.split("\n")[:len(lines)], 1):
        kinds.setdefault(n, (former_kind(line) or "scanner-flagged") if n in hidden else None)
        lines[n - 1] = f"[REDACTED:{kinds[n]}]" if n in hidden else line
    return [lines, redacted_lines(text, hidden)]


def _same_content(cite: str, digest: str, forms: list[list[str]]) -> bool:
    """The hash is the one of these lines before the rules changed, so the lines are proven to be the same."""
    _, start, end = parse(cite)
    return any(end <= len(lines) and range_hash(lines[start - 1:end]) == digest for lines in forms)


def renew_hashes(entries: list[dict], texts: dict[str, str], before: dict, after: dict) -> dict:
    """{(citation, hash): new hash} for anchors in unchanged files (`texts`) whose lines are the same and only what
    is hidden differs. Nothing is searched; an anchor of other content keeps its hash."""
    out, lines, forms = {}, {}, {}
    for entry in entries:
        for cite, digest in (entry.get("anchors") or {}).items():
            path = parse(cite)[0]
            if digest is None or path not in texts or cite in entry.get("stale_citations", ()):
                continue
            if path not in lines:
                lines[path] = redacted_lines(texts[path], after.get(path))
                forms[path] = former_lines(texts[path], before.get(path, []))
            new = anchors_for([cite], lines)[cite]
            if new and new != digest and _same_content(cite, digest, forms[path]):
                out[(cite, digest)] = new
    return out


def renewed(entry: dict, renewals: dict) -> dict[str, str]:
    kept = entry.get("stale_citations", ())
    return {c: renewals[(c, h)] for c, h in (entry.get("anchors") or {}).items() if (c, h) in renewals and c not in kept}


def apply_hashes(pack: Path, entry: dict, hashes: dict[str, str]) -> None:
    """Store new hashes of the same citations in the document and its manifest entry."""
    entry["anchors"] = {**entry["anchors"], **hashes}
    p = pk.doc_path(pack, entry["id"])
    if p.is_file():
        meta, body = pk.read_document(p)
        meta["anchors"] = {**(meta.get("anchors") or {}), **hashes}
        pk.write_document(pack, meta, body)


def check_anchors(entries: list[dict], texts: dict[str, str], redactions: dict, present: set[str],
                  hidden: dict | None = None) -> dict:
    """{(citation, hash): "same" | "changed" | moved citation} for anchors in changed (`texts`) or removed files.
    `hidden`: lines hidden by other rules; an anchor over them is not searched, because hidden lines look alike."""
    results, lines = {}, {}
    for entry in entries:
        for cite, digest in (entry.get("anchors") or {}).items():
            path = parse(cite)[0]
            if digest is None or (path not in texts and path in present) or (cite, digest) in results:
                continue
            if path not in texts:
                results[(cite, digest)] = "changed"
                continue
            if path not in lines:
                lines[path] = redacted_lines(texts[path], redactions.get(path))
            search = not _covers(cite, (hidden or {}).get(path))
            results[(cite, digest)] = locate(lines[path], cite, digest, search)
    return results


def stale_citations(entry: dict, changed: set[str], results: dict) -> list[str]:
    """Citations of a document whose content changed: by range with anchors, by file without them."""
    anchors = entry.get("anchors")
    if anchors is None:
        return sorted(set(entry.get("citations", [])) & changed)
    return sorted(c for c, h in anchors.items() if parse(c)[0] in changed
                  and (h is None or results.get((c, h), "changed") == "changed"))


def moves(entry: dict, results: dict) -> dict[str, str]:
    return {c: r for c, h in (entry.get("anchors") or {}).items()
            if (r := results.get((c, h))) not in (None, "same", "changed")}


def apply_moves(pack: Path, entry: dict, moved: dict[str, str]) -> None:
    """Re-anchor moved citations in the stored document (body, citations, anchors) and its manifest entry."""
    p = pk.doc_path(pack, entry["id"])
    if not p.is_file():
        return
    meta, body = pk.read_document(p)
    body = pk.CITATION.sub(lambda m: f"[{moved.get(m.group(0)[1:-1], m.group(0)[1:-1])}]", body)
    meta["citations"] = sorted({moved.get(c, c) for c in meta.get("citations", [])})
    meta["anchors"] = {moved.get(c, c): h for c, h in (meta.get("anchors") or {}).items()}
    pk.write_document(pack, meta, body)
    entry["anchors"] = {moved.get(c, c): h for c, h in (entry.get("anchors") or {}).items()}


# ---------- ragpack check ----------

class _Repo:
    """Reads each scanned file of the repository once: (sha256 of the bytes, redacted lines) or None. For a pack of an
    older format a cited file is read a second time."""

    def __init__(self, pack: Path, manifest: dict):
        self.root, self.manifest, self.cache = pk.repo_root(pack), manifest, {}
        self.other_format, self.forms = other_format(manifest), {}

    def former(self, path: str) -> list[list[str]]:
        if path not in self.forms:
            text = decode((self.root / path).read_bytes())
            self.forms[path] = former_lines(text, self.manifest["redactions"].get(path, []))
        return self.forms[path]

    def get(self, path: str):
        if path not in self.cache:
            try:
                data = (self.root / path).read_bytes()
                self.cache[path] = (hashlib.sha256(data).hexdigest(),
                                    redacted_lines(decode(data), self.manifest["redactions"].get(path)))
            except OSError:
                self.cache[path] = None
        return self.cache[path]


def _candidates(body: str, files: dict) -> list[str]:
    found = (m.group(0)[1:-1] for m in pk.CITATION.finditer(pk.without_diagrams(body)))
    return list(dict.fromkeys(c for c in found if parse(c)[0] in files or "/" in parse(c)[0]
                              or pk.FILE_EXTENSION.search(parse(c)[0])))


def _check_cite(cite: str, digest: str | None, repo: _Repo) -> tuple[str, str]:
    """("fresh" | "stale" | "broken" | "moved", reason or new citation) for one citation."""
    path, start, end = parse(cite)
    if path not in repo.manifest["files"]:
        return "broken", "file not in the scanned repository"
    got = repo.get(path)
    if got is None:
        return "broken", "file not found in the repository"
    sha, lines = got
    outside = start is not None and not 1 <= start <= end <= len(lines)
    if digest and start is not None:
        if (repo.other_format and sha == repo.manifest["files"][path]
                and _same_content(cite, digest, repo.former(path))):
            return "fresh", ""  # only the redaction rules changed; the next scan renews the hash
        hidden = repo.manifest["redactions"].get(path) if repo.other_format else None
        state = locate(lines, cite, digest, search=not _covers(cite, hidden))
        if state not in ("same", "changed"):
            return "moved", state
        if state == "changed":
            return ("broken", f"lines outside 1-{len(lines)}") if outside else ("stale", "cited lines changed")
        return "fresh", ""
    if outside:
        return "broken", f"lines outside 1-{len(lines)}"
    return ("stale", "file changed since the last scan") if sha != repo.manifest["files"][path] else ("fresh", "")


def _module_reasons(doc_id: str, cmap: dict, repo: _Repo) -> list[str]:
    names = {m["name"] for m in cmap.get("modules", []) if pk.module_doc_id(m["name"]) == doc_id}
    files = [f["path"] for f in cmap.get("files", []) if codemap.module_of(f["path"]) in names]
    return [f"module file {p} changed or removed since the last scan" for p in files
            if (repo.get(p) or ("",))[0] != repo.manifest["files"].get(p)]


def _check_doc(pack: Path, entry: dict, repo: _Repo, cmap: dict, out: dict) -> None:
    meta, body = pk.read_document(pk.doc_path(pack, entry["id"]))
    reasons = ["marked stale by the last scan"] if entry["status"] == "stale" else []
    anchors = meta.get("anchors") or {}
    for cite in _candidates(body, repo.manifest["files"]):
        state, info = _check_cite(cite, anchors.get(cite), repo)
        if state == "stale":
            reasons.append(f"{cite}: {info}")
        elif state == "broken":
            out["broken_citations"].append({"doc_id": entry["id"], "citation": cite, "reason": info})
        elif state == "moved":
            out["moved_citations"].append({"doc_id": entry["id"], "citation": cite, "now": info})
    if entry["id"].startswith("modules/"):
        reasons += _module_reasons(entry["id"], cmap, repo)
    if reasons:
        out["stale"].append({"doc_id": entry["id"], "reasons": reasons})


def report(pack: Path) -> dict:
    """Compare the pack with the repository as it is now. Reports IDs, citations and reasons, never content."""
    manifest = pk.load_manifest(pack)
    repo, cmap = _Repo(pack, manifest), pk.load_json(pack, "codemap.json", {"modules": [], "files": []})
    out = {"ok": True, "documents": 0, "fresh": 0, "stale": [], "broken_citations": [], "moved_citations": []}
    for entry in manifest["documents"]:
        if entry["status"] == "pending" or not pk.doc_path(pack, entry["id"]).is_file():
            continue
        out["documents"] += 1
        before = (len(out["stale"]), len(out["broken_citations"]))
        _check_doc(pack, entry, repo, cmap, out)
        out["fresh"] += before == (len(out["stale"]), len(out["broken_citations"]))
    out["ok"] = not out["stale"] and not out["broken_citations"]
    return out
