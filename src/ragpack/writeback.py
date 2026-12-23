"""Write-back as a .patch: every path under ragpack/.ai-context/; the target is never touched."""

import difflib
from pathlib import Path

from ragpack.pack import repo_root
from ragpack.redact import redact_text, scrub_paths

PREFIX = "ragpack/.ai-context"
LOCAL_ONLY = {"repo_path.json", "vectors.npy"}  # machine-specific or binary

GUIDE = """# Agent guide

This repository has a ragpack knowledge pack in `ragpack/.ai-context/`.

- Start with `ragpack/.ai-context/llms.txt`; read the documents it links before exploring code.
- `chunks.jsonl` holds retrievable sections with source citations (`path:start-end`).
- `findings.json` lists security findings by location; secret values are never included.
- Statements marked *(inferred)* have no direct source evidence; verify them in the code.
- If the code has changed since the pack's revision (see `manifest.json`), rescan with ragpack.
"""


def pack_files(pack: Path) -> dict[str, str]:
    repo = str(repo_root(pack)) if (pack / "repo_path.json").is_file() else None
    files = {}
    for p in sorted(pack.rglob("*")):
        rel = p.relative_to(pack).as_posix()
        if p.is_file() and rel not in LOCAL_ONLY and not rel.startswith("eval/draft") and not rel.endswith((".lock", ".tmp")):
            # Last guard: nothing written into the target repository may name a local path or hold a secret.
            files[f"{PREFIX}/{rel}"] = redact_text(scrub_paths(p.read_text(encoding="utf-8"), repo))[0]
    files[f"{PREFIX}/AGENTS.md"] = GUIDE
    files[f"{PREFIX}/CLAUDE.md"] = "@AGENTS.md\n"  # Claude Code imports the guide
    return files


def file_diff(path: str, old: str | None, new: str) -> str:
    if old == new:
        return ""
    header = f"diff --git a/{path} b/{path}\n" + ("new file mode 100644\n" if old is None else "")
    lines = list(difflib.unified_diff((old or "").splitlines(keepends=True), new.splitlines(keepends=True),
                                      "/dev/null" if old is None else f"a/{path}", f"b/{path}"))
    lines = [ln if ln.endswith("\n") else ln + "\n\\ No newline at end of file\n" for ln in lines]
    return header + "".join(lines)


def write_back(pack: Path, repo: Path, patch: Path | None = None) -> dict:
    repo = Path(repo)
    files = pack_files(pack)
    parts = []
    for path, text in files.items():
        target = repo / path
        old = target.read_text(encoding="utf-8") if target.is_file() else None
        parts.append(file_diff(path, old, text))
    patch = Path(patch) if patch else pack.parent / f"{pack.name}-ai-context.patch"
    patch.write_text("".join(parts), encoding="utf-8", newline="\n")
    return {"patch_path": str(patch), "files": sorted(files)}
