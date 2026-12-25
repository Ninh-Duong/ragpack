"""Freshness per cited line range: anchors (short hashes of cited lines), re-anchoring and `ragpack check`.

Hashes are computed from the secret-redacted text (the text `read_file` returns), so no value derived from a
secret is stored. A whole-file citation has a `null` anchor and keeps file-level freshness.
"""

import hashlib
import re
from pathlib import Path

from ragpack import codemap
from ragpack import pack as pk
from ragpack.redact import redact_text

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


def locate(lines: list[str], cite: str, digest: str) -> str:
    """"same" when the content is still at its lines, the moved citation when found elsewhere, else "changed"."""
    _, start, end = parse(cite)
    if end <= len(lines) and range_hash(lines[start - 1:end]) == digest:
        return "same"
    new = find_range(lines, end - start + 1, digest, start)
    return "changed" if new is None else _moved(cite, new)


def watched(manifest: dict | None) -> set[str]:
    """Files cited by range anchors of the documents of a manifest."""
    return {parse(c)[0] for d in (manifest or {}).get("documents", []) for c, h in (d.get("anchors") or {}).items()
            if h}


def check_anchors(entries: list[dict], texts: dict[str, str], redactions: dict, present: set[str]) -> dict:
    """{(citation, hash): "same" | "changed" | moved citation} for anchors in changed (`texts`) or removed files."""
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
            results[(cite, digest)] = locate(lines[path], cite, digest)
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
    """Reads each scanned file of the repository at most once: (sha256 of the bytes, redacted lines) or None."""

    def __init__(self, pack: Path, manifest: dict):
        self.root, self.manifest, self.cache = pk.repo_root(pack), manifest, {}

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
        state = locate(lines, cite, digest)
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
