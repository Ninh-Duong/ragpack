"""Change impact: files changed in git, and the modules, documents and importing files they affect."""

import re
from pathlib import Path

from ragpack import graph, programs
from ragpack.codemap import module_names, module_of
from ragpack.pack import load_json, load_manifest, module_doc_id, repo_root

REVISION = re.compile(r"^[\w./@^~{}:+-]+$")


def _git_paths(repo: Path, *args: str) -> list[str]:
    r = programs.git(repo, *args)
    if r.returncode:
        error = r.stderr.decode("utf-8", "replace").strip()
        raise ValueError(f"git {args[0]} failed: {error.splitlines()[0] if error else r.returncode}")
    return [p for p in r.stdout.decode("utf-8", "replace").split("\0") if p]


def changed_files(repo: Path, base: str | None = None) -> list[str]:
    """Paths changed in the working tree against `base` (default HEAD), plus untracked, not ignored files."""
    base = base or "HEAD"
    if base.startswith("-") or not REVISION.match(base):
        raise ValueError(f"invalid base revision {base!r}")
    diff = _git_paths(repo, "diff", "--no-ext-diff", "--no-textconv", "--name-only", "-z", base, "--")
    untracked = _git_paths(repo, "ls-files", "-o", "--exclude-standard", "-z")
    return sorted(set(diff) | set(untracked))


def impact(pack: Path, base: str | None = None) -> dict:
    """Changed paths, their modules, the documents they affect and the files that import them (no content)."""
    changed = changed_files(repo_root(pack), base)
    cmap = load_json(pack, "codemap.json", {"modules": [], "files": []})
    modules = sorted({module_of(p, module_names(cmap)) for p in changed})
    by = graph.importers(cmap)
    importers = sorted({i for p in changed for i in by.get(p, [])} - set(changed))
    stale = {module_doc_id(m) for m in modules} | {"tree"} if changed else set()
    docs = [d["id"] for d in load_manifest(pack)["documents"]
            if d["id"] in stale or set(d.get("citations", [])) & set(changed)]
    return {"base": base or "HEAD", "changed": changed, "modules": modules, "documents": docs,
            "importers": importers}
