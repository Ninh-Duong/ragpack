"""Where packs are on disk: size, a copy to study, and deletion that only reports what really happened.

Deletion touches ragpack's own data only. A pack in the data folder is moved aside and removed as a whole; a
pack in a folder the user chose (`--out`) loses only the files ragpack writes, because the user's own files
may be next to them. Links and junctions are never followed, and a folder that holds a repository is refused.
"""

import contextlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import uuid
from collections import Counter
from pathlib import Path

from ragpack import ingest, jsonio, registry
from ragpack.pack import MODEL_DOCS, SCAN_DOCS, doc_path, load_manifest, read_document, run_lock
from ragpack.paths import data_dir, pack_dir_for, path_hash
from ragpack.redact import redact_text, scrub_paths

DELETING = ".deleting"
RETRY_SECONDS = 3.0  # antivirus and search indexers hold new files for a moment
LOCAL_ONLY = {"repo_path.json", "eval/draft.json", "code.jsonl"}
FILES = ["codemap.json", "findings.json", "findings.sarif", "sbom.cdx.json", "steering.json", "chunks.jsonl",
         "code.jsonl", "vectors.npy", "llms.txt", "llms-full.txt", "eval/report.json", "eval/draft.json", "repo_path.json"]
MANIFEST = "manifest.json"
MARKS = ("codemap.json", "chunks.jsonl", "vectors.npy", "findings.sarif", "repo_path.json")  # names only ragpack uses
MAX_PATH = 259  # Windows programs without long path support open nothing longer
_LEFTOVER = re.compile(r"(?P<pack>.+?)(?:\.\d+)?\.deleting")
_WORK_FILE = re.compile("(?:" + "|".join(re.escape(n) for n in [*FILES, MANIFEST, "write-run"] if "/" not in n)
                        + r")(?:\.lock|(?:\.\d+\.\d+)?\.tmp)")
_PACK_NAME = re.compile(r".+-[0-9a-f]{8}")
_DOC_ID = re.compile(r"[\w.-]+(?:/[\w.-]+)*")
_LINK_TAGS = {getattr(stat, "IO_REPARSE_TAG_SYMLINK", None), getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", None)} - {None}


class DeleteError(ValueError):
    """The data was not, or not completely, deleted; `left` names what remains of a deletion that began."""

    def __init__(self, message: str, left: list[str] = ()):
        super().__init__(message)
        self.left = list(left)


# ---------- finding packs ----------

def _packs() -> Path:
    return data_dir() / "packs"


def _normal(path: str | Path) -> Path:
    """One spelling for a folder: no \\\\?\\ prefix, no short (8.3) names. A link stays a link, so it can be refused."""
    given = Path(os.path.abspath(path))
    plain = registry.plain_path(given)
    if given != plain and given.exists() and not registry.same_file(given, plain):
        return given  # a name only the prefix can express, such as one that ends with a dot
    return Path(os.path.realpath(plain)) if plain.exists() and not _is_link(plain) else plain


def _long(path: Path) -> Path:
    """The same path for file operations, so that names beyond 260 characters work on Windows."""
    text = os.path.abspath(path)
    prefix = "\\\\?\\"
    if os.name != "nt" or text.startswith(prefix):
        return Path(text)
    return Path(prefix + ("UNC" + text[1:] if text.startswith("\\\\") else text))


def _is_link(path: Path | os.DirEntry) -> bool:
    """Symbolic link or junction. Other reparse points (such as OneDrive files) are ordinary files."""
    try:
        st = path.stat(follow_symlinks=False)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or getattr(st, "st_reparse_tag", 0) in _LINK_TAGS


def _in_data(pack: Path) -> bool:
    """Directly in <data folder>/packs, where every folder belongs to ragpack."""
    return registry.same_path(pack.parent, _packs())


def is_outside(pack: Path) -> bool:
    return not _in_data(pack)


def _manifest(pack: Path) -> dict | None:
    """The manifest when it is ragpack's: a browser extension or a web app has a manifest.json too."""
    try:
        data = load_manifest(pack)
        valid = "pack_format_version" in data and isinstance(data["repo"]["name"], str)
        return data if valid and all(isinstance(d["id"], str) and d["status"] for d in data["documents"]) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _unfinished(pack: Path) -> bool:
    return _in_data(pack) and pack.name.endswith(DELETING)


def _leftovers(pack: Path) -> list[Path]:
    """What interrupted deletions of `pack` left behind."""
    if not _in_data(pack) or not _packs().is_dir():
        return []
    matches = ((p, _LEFTOVER.fullmatch(p.name)) for p in sorted(_packs().iterdir()))
    return [p for p, m in matches if m and m["pack"] == pack.name and p.is_dir()]


def locate(arg: str | Path) -> Path:
    """The folder of a pack, given as the folder or as its repository; also an unfinished deletion."""
    path = _normal(arg)
    listed = [Path(e["pack"]) for e in registry.load() if registry.same_path(e["path"], path)]
    candidates = [p for p in (path, *listed, pack_dir_for(path)) if p.is_absolute()]
    for p in candidates:
        if p.is_dir() and (_in_data(p) or _manifest(p)):
            return _normal(p)
    for p in candidates:
        if left := _leftovers(p):
            return left[0]
    raise FileNotFoundError(f"no pack found for {arg}; run 'ragpack scan' first")


# ---------- ragpack's own files in a pack ----------

def _own_file(pack: Path, rel: str) -> Path | None:
    """The regular file `rel` of the pack, unless a link is on the way to it."""
    path = pack
    for part in rel.split("/"):
        path = path / part
        if _is_link(path):
            return None
    return path if path.is_file() else None


def _document(pack: Path, doc_id: str) -> tuple[Path, dict, str] | None:
    """(path, front matter, body) of a document ragpack wrote; None for a bad id or a file of the user."""
    if not _DOC_ID.fullmatch(doc_id) or any(not part.strip(".") for part in doc_id.split("/")):
        return None
    path = _own_file(pack, doc_path(pack, doc_id).relative_to(pack).as_posix())
    try:
        meta, body = read_document(path) if path else ({}, "")
    except ValueError:
        return None
    return (path, meta, body) if isinstance(meta, dict) and meta.get("id") == doc_id else None


def _is_evaluation(path: Path) -> bool:
    """eval/report.json or eval/draft.json as ragpack writes them; other programs use these names too."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return False
    if path.name == "report.json":
        return isinstance(data, dict) and {"score", "total", "supported", "items"} <= data.keys()
    return isinstance(data, list) and bool(data) and all(
        isinstance(i, dict) and {"question", "retrieved", "citation_match", "judge"} <= i.keys() for i in data)


def _own_files(pack: Path) -> list[Path]:
    """Every file ragpack wrote there, the manifest last: while it exists, a failed deletion can be repeated."""
    documents = (_document(pack, d["id"]) for d in load_manifest(pack)["documents"])
    found = [_own_file(pack, name) for name in FILES] + [d[0] for d in documents if d]
    if not _in_data(pack):
        found = [p for p in found if p and (p.parent.name != "eval" or _is_evaluation(p))]
    found += [_own_file(pack, e.name) for e in os.scandir(pack) if _WORK_FILE.fullmatch(e.name)]
    return list(dict.fromkeys(p for p in [*found, _own_file(pack, MANIFEST)] if p))


# ---------- size and overview ----------

def _size(path: Path) -> int:
    """Bytes of a file, or of everything below a folder; what vanishes meanwhile counts as nothing."""
    try:
        if path.is_file():
            return path.stat().st_size
        with os.scandir(path) as entries:
            return sum(_size_of(e) for e in entries)
    except OSError:
        return 0


def _size_of(entry: os.DirEntry) -> int:
    if _is_link(entry):
        return 0
    try:
        return _size(Path(entry.path)) if entry.is_dir() else entry.stat(follow_symlinks=False).st_size
    except OSError:
        return 0


def info(pack: Path) -> dict:
    """PackInfo of the contract. In a folder the user chose, only ragpack's files are counted."""
    manifest, inside, unfinished = _manifest(pack), _in_data(pack), _unfinished(pack)
    size = _size(_long(pack)) if inside else sum(_size(p) for p in _own_files(_long(pack)))
    left = _LEFTOVER.fullmatch(pack.name)
    name = manifest["repo"]["name"] if manifest else re.sub(r"-[0-9a-f]{8}$", "", left["pack"] if left else pack.name)
    return {"pack": str(pack), "repo": name, "bytes": size,
            "documents": {} if unfinished or not manifest else dict(Counter(d["status"] for d in manifest["documents"])),
            "listed": any(registry.same_path(e["pack"], pack) for e in registry.load()),
            "unfinished": unfinished, "outside": not inside, "damaged": manifest is None and not unfinished,
            **{kind: sum(1 for _ in (data_dir() / kind / pack.name).glob(pattern))  # kept outside the pack
               for kind, pattern in (("chats", "*.json"), ("people", "*/study.json"))}}


def overview() -> dict:
    """The data folder, every pack in it or in the list, and list entries whose pack is gone."""
    inside = sorted(p for p in _packs().iterdir() if p.is_dir()) if _packs().is_dir() else []
    outside, missing = [], []
    for e in registry.load():
        pack = Path(e["pack"])
        if pack.is_absolute() and _in_data(pack) and pack.is_dir():
            continue
        if pack.is_absolute() and _manifest(pack):
            outside.append(pack)
        else:
            missing.append({"path": e["path"], "name": e["name"], "pack": e["pack"],
                            "exists": pack.is_absolute() and pack.is_dir()})
    return {"data_dir": os.path.abspath(data_dir()), "bytes": _size(_long(data_dir())),
            "packs": [info(p) for p in [*inside, *dict.fromkeys(outside)]], "missing": missing}


# ---------- delete ----------

def _retry(action):
    """Repeat while Windows reports the file as in use, for at most RETRY_SECONDS."""
    deadline = time.monotonic() + RETRY_SECONDS
    while True:
        try:
            return action()
        except PermissionError:
            if time.monotonic() > deadline:
                raise
            time.sleep(0.1)


def _names(folder: Path) -> list[str]:
    """Files below the folder; links are named, not followed."""
    out = []
    for root, dirs, files in os.walk(folder):
        links = [d for d in dirs if _is_link(Path(root, d))]
        dirs[:] = [d for d in dirs if d not in links]
        out += [Path(root, n).relative_to(folder).as_posix() for n in [*files, *links]]
    return sorted(out)


def _writable(folder: Path) -> None:
    """Clear read-only marks, which stop a deletion on Windows."""
    for path in (folder / n for n in _names(folder)):
        if not _is_link(path):
            try:
                path.chmod(stat.S_IREAD | stat.S_IWRITE)
            except OSError:
                pass  # what stays is reported


def _remove_tree(folder: Path) -> bool:
    """Delete a folder of ragpack; True only when it is really gone."""
    deadline = time.monotonic() + RETRY_SECONDS
    while True:
        shutil.rmtree(folder, ignore_errors=True)
        if not os.path.lexists(folder):
            return True
        if time.monotonic() > deadline:
            return False
        _writable(folder)
        time.sleep(0.1)


def _partly(folder: Path, left: list[str]) -> DeleteError:
    more = f" and {len(left) - 5} more" if len(left) > 5 else ""
    return DeleteError(f"not everything was deleted; left in {registry.plain_path(folder)}: {', '.join(left[:5])}{more}. "
                       "Close the programs that use it and delete again", left)


def _in_use(folder: Path, e: OSError) -> DeleteError:
    folder = registry.plain_path(folder)
    if isinstance(e, FileNotFoundError):
        return DeleteError(f"nothing was deleted: {folder} was changed or removed by another program meanwhile")
    return DeleteError(f"nothing was deleted: a program is using the folder {folder} ({e.strerror}). "
                       "Close it and try again")


def _aside(pack: Path) -> Path:
    names = (pack.with_name(pack.name + (f".{n}" if n else "") + DELETING) for n in range(1000))
    return next(p for p in names if not os.path.lexists(p))


def _delete_folder(pack: Path) -> dict:
    size, aside = _size(pack), pack
    if not pack.name.endswith(DELETING):
        aside = _aside(pack)
        try:
            _retry(lambda: os.rename(pack, aside))  # refused while a file is open, so the pack stays whole
        except OSError as e:
            raise _in_use(pack, e)
    if not _remove_tree(aside):
        raise _partly(aside, _names(aside) or [aside.name])
    if os.path.lexists(pack):
        raise DeleteError(f"{registry.plain_path(pack)} was created again by another program", [pack.name])
    return {"deleted": True, "bytes": size}


def _delete_files(pack: Path) -> dict:
    """Delete ragpack's files from a folder the user chose, then the folders that are empty now."""
    try:
        files = _own_files(pack)
        size = sum(_size(p) for p in files)
        if os.name == "nt":
            for p in files:  # renaming a file to its own name fails while a program has it open
                _retry(lambda p=p: os.rename(p, p))
    except OSError as e:
        raise _in_use(pack, e)
    for p in files:
        try:
            if os.name == "nt" and not os.access(p, os.W_OK):
                p.chmod(stat.S_IREAD | stat.S_IWRITE)  # Windows deletes no read-only file
            _retry(p.unlink)
        except FileNotFoundError:
            pass
        except OSError:
            break  # the manifest is last and stays, so deleting again works
    if left := [p.relative_to(pack).as_posix() for p in files if os.path.lexists(p)]:
        raise _partly(pack, left)
    folders = {parent for p in files for parent in p.parents if parent.is_relative_to(pack)}
    for folder in sorted(folders, key=lambda f: len(f.parts), reverse=True):
        try:
            folder.rmdir()  # only an empty folder
        except OSError:
            pass
    kept = sorted(p.name for p in pack.iterdir() if p not in folders or _names(p)) if pack.is_dir() else []
    return {"deleted": True, "bytes": size, **({"kept": kept} if kept else {})}


def _identity(folder: Path) -> tuple | None:
    try:
        st = os.stat(folder)
        return st.st_dev, st.st_ino
    except OSError:
        return None


@contextlib.contextmanager
def _held(pack: Path):
    """run_lock on a pack that exists. The lock creates a missing folder, so one that vanished is removed again."""
    before = _identity(pack)
    gone = FileNotFoundError(2, f"no pack found: {registry.plain_path(pack)} does not exist any more")
    if before is None:
        raise gone
    with run_lock(pack):
        same = _identity(pack) == before
        if same:
            yield
    if not same:
        with contextlib.suppress(OSError):
            (pack / "write-run.lock").unlink()
            pack.rmdir()  # only when nothing else is in it
        raise gone


def _refusal(pack: Path) -> str | None:
    """Why this folder must not be deleted, else None."""
    if _is_link(pack):
        return f"{pack} is a link to another folder"
    inside = _in_data(pack)
    if inside and _is_link(_packs()):
        return f"{_packs()} is a link to another folder"
    if os.path.lexists(pack / ".git"):
        return f"{pack} is a git repository"
    for e in registry.load():
        repo = Path(e["path"])
        if any(registry.same_path(p, pack) for p in (repo, *repo.parents)):
            return f"{pack} holds the repository {repo}"
    if pack.is_dir() and _manifest(pack):
        return None
    shaped = _PACK_NAME.fullmatch(pack.name) or pack.name.endswith(DELETING) or any(_own_file(pack, n) for n in MARKS)
    return None if inside and pack.is_dir() and shaped else f"{pack} is not a ragpack pack"


def delete_data(pack: Path) -> dict:
    """Delete the data of a pack; the repository list is not changed. DeleteError when anything stays."""
    pack = _normal(pack)
    if reason := _refusal(pack):
        raise DeleteError(f"nothing was deleted: {reason}")
    inside, folder = _in_data(pack), _long(pack)
    try:
        with _held(folder):
            pass  # released before the move: its file is in the folder, and Windows moves no folder in use
    except OSError as e:
        raise _in_use(pack, e)
    except ValueError as e:
        raise DeleteError(f"nothing was deleted: {e}")
    return _delete_folder(folder) if inside else _delete_files(folder)


def delete(arg: str | Path) -> dict:
    """Delete a pack, then its list entry; the entry stays when the deletion fails."""
    pack = locate(arg)
    left = _LEFTOVER.fullmatch(pack.name) if _in_data(pack) else None
    original = pack.with_name(left["pack"]) if left else pack
    entries = registry.entries_of(original)  # compared while the folder exists
    result = delete_data(pack)
    if left and original.is_dir():  # the repository has been scanned again since
        return result
    return result if registry.forget(entries) else {**result, "entry_kept": True}


def existing(pack: str | Path) -> Path | None:
    """The folder of a listed pack or what a failed deletion left of it; None when there is nothing."""
    pack = Path(pack)
    if not pack.is_absolute():
        raise DeleteError(f"nothing was deleted: the list has no full path for the pack {pack}")
    return pack if os.path.lexists(pack) else next(iter(_leftovers(pack)), None)


# ---------- move to another repository folder ----------

def _check_same_repository(manifest: dict, new: Path) -> None:
    """ValueError unless `new` is the folder that was scanned: its git history has the commit with these files."""
    commit = str(manifest["revision"].get("commit") or "")
    if not re.fullmatch(r"[0-9a-f]{40,64}", commit):
        raise ValueError("the pack was scanned without a commit, so nothing proves that this is the same repository")
    if not new.is_dir():
        raise ValueError(f"{new} is not a folder")
    ingest.git(new, "rev-parse", "--git-dir")  # says so when it is no git repository
    try:
        ingest.git(new, "cat-file", "-e", commit + "^{commit}")
        tracked = {n for n in ingest.git(new, "ls-tree", "-r", "--name-only", "-z", commit).split("\0") if n}
    except ValueError:
        raise ValueError(f"{new} is another repository: it does not have the scanned commit {commit[:10]}") from None
    known = manifest["files"].keys() | {s["path"] for s in manifest["skipped_paths"]}
    if 2 * len(tracked & known) < len(tracked) or not (tracked or new.joinpath(".git").exists()):
        raise ValueError(f"{new} is not the folder that was scanned; choose the same folder of the repository")


def _checked_move(old: str, new: Path) -> tuple[Path, dict]:
    """(pack, manifest) that may move from `old` to `new`; ValueError with the reason when it must not."""
    entries = registry.load()
    entry = next((e for e in entries if e["path"] == old), None)
    if entry is None:
        raise ValueError(f"{old} is not in the repository list")
    if any(registry.same_path(e["path"], new) for e in entries):
        raise ValueError(f"{new} is already in the repository list")
    pack = Path(entry["pack"])
    if not os.path.lexists(pack) and pack.is_relative_to(old):
        pack = new / pack.relative_to(old)  # a pack inside the repository moved with it
    if _is_link(pack):
        raise ValueError(f"{pack} is a link to another folder")
    manifest = _manifest(pack)
    if manifest is None:
        raise ValueError(f"no usable pack in {pack}")
    if len(registry.entries_of(entry["pack"])) > 1:
        raise ValueError(f"another repository uses the pack {pack} too")
    _check_same_repository(manifest, new)
    if os.path.lexists(pack_dir_for(new)):
        raise ValueError(f"{new} already has a pack: {pack_dir_for(new)}")
    return pack, manifest


def _repoint(folder: Path, target: Path, old: str, new: Path) -> None:
    """Write the new repository folder into the pack and the list; on a failure the files are as before."""
    names = ("repo_path.json", MANIFEST)
    before = {n: (folder / n).read_bytes() for n in names if (folder / n).is_file()}
    try:
        with _held(folder):
            jsonio.write_json(folder / "repo_path.json", {"path": str(new)}, indent=None)
            repo = {"name": new.name, "path_hash": path_hash(new)}
            jsonio.update_json(folder / MANIFEST, lambda m: {**m, "repo": {**m["repo"], **repo}})
            registry.relocate(old, new, target)
    except BaseException:
        for name, data in before.items():
            _retry(lambda name=name, data=data: (folder / name).write_bytes(data))
        raise


def move(old: str | Path, new: str | Path) -> dict:
    """Give the pack of a moved repository to its new folder, documents included. Nothing changes on a failure."""
    old, new = str(Path(old).resolve()), Path(new).resolve()
    pack, _ = _checked_move(old, new)
    target = pack_dir_for(new) if _in_data(pack) else pack
    source, folder = _long(pack), _long(target)
    try:
        with _held(source):
            pass  # released before the move: Windows moves no folder with an open file
        if folder != source:
            _retry(lambda: os.rename(source, folder))
        try:
            _repoint(folder, target, old, new)
        except BaseException:
            if folder != source:
                _retry(lambda: os.rename(folder, source))
            raise
    except OSError as e:
        raise ValueError(f"the pack was not moved: {e.strerror or e}. Close the programs that use {pack} and try again")
    return {"moved": True, "path": str(new), "name": new.name, "pack": str(target)}


# ---------- copy ----------

class _Cleaner:
    """The filter of exports._clean, also for keys. Code maps repeat names and paths, so results are remembered."""

    def __init__(self, repo: str | None):
        self.repo, self.seen = repo, {}

    def text(self, text: str) -> str:
        if (known := self.seen.get(text)) is not None:
            return known
        scrubbed = scrub_paths(text, self.repo) if "/" in text or "\\" in text else text  # no path without a slash
        cleaned = redact_text(scrubbed)[0]
        if len(text) < 200:
            self.seen[text] = cleaned
        return cleaned

    def value(self, obj):
        if isinstance(obj, str):
            return self.text(obj)
        if isinstance(obj, dict):
            return {scrub_paths(k, self.repo) if "/" in k or "\\" in k else k: self.value(v) for k, v in obj.items()}
        return [self.value(v) for v in obj] if isinstance(obj, list) else obj

    def json(self, text: str, indent: int | None = 1) -> str:
        """The same text unless a value or key had to be cleaned, so content and layout stay as they are."""
        data = json.loads(text)
        cleaned = self.value(data)
        return text if cleaned == data else json.dumps(cleaned, indent=indent)

    def file(self, path: Path) -> bytes:
        raw = path.read_bytes()
        if path.suffix == ".npy":
            return raw
        text = raw.decode("utf-8")
        if path.suffix == ".jsonl":
            return "\n".join(self.json(line, None) if line.strip() else line for line in text.split("\n")).encode()
        return (self.json(text) if path.suffix in (".json", ".sarif") else self.text(text)).encode()


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _copy_all(pack: Path, target: Path, clean: _Cleaner) -> None:
    for path in _own_files(pack):
        rel = path.relative_to(pack).as_posix()
        if rel not in LOCAL_ONLY and not _WORK_FILE.fullmatch(rel):
            _write(target / rel, clean.file(path))


def _start_page(manifest: dict, links: list[str], unwritten: list[str], stale: int, full: bool) -> str:
    revision = str((manifest.get("revision") or {}).get("commit") or "no commit")[:12]
    lines = [f"# {manifest['repo']['name']}", "",
             f"Documents written by ragpack from revision {revision}, scanned {manifest.get('created_at', '')[:10]}.", "",
             f"{len(links)} of {len(links) + len(unwritten)} documents are here: {len(unwritten)} not written yet, "
             f"{stale} out of date.", "", "## Documents", "", *links]
    if full:
        lines += ["", "The written documents in one file: [llms-full.txt](llms-full.txt)"]
    if unwritten:
        lines += ["", "## Not written yet", "", *(f"- {doc_id}" for doc_id in unwritten)]
    return "\n".join(lines) + "\n"


def _copy_docs(pack: Path, target: Path, clean: _Cleaner, manifest: dict) -> None:
    """Document bodies without their JSON header, which Markdown viewers show as text, and a start page."""
    order = {doc_id: i for i, doc_id in enumerate(MODEL_DOCS)}
    fixed = len(order) + 1  # tree and security are reference material: last
    entries = sorted(manifest["documents"], key=lambda d: order.get(d["id"], fixed if d["id"] in SCAN_DOCS else fixed - 1))
    links, unwritten, stale = [], [], 0
    for d in entries:
        document = None if d["status"] == "pending" else _document(pack, d["id"])
        if not document:
            unwritten.append(clean.text(d["id"]))
            continue
        _, meta, body = document
        _write(target / f"{d['id']}.md", (clean.text(body).strip() + "\n").encode())
        title = re.sub(r"([\[\]\\])", r"\\\1", " ".join(clean.text(str(meta.get("title") or d["id"])).split()))
        stale += d["status"] == "stale"
        links.append(f"- [{title}]({d['id']}.md)" + (" (out of date)" if d["status"] == "stale" else ""))
    if full := _own_file(pack, "llms-full.txt"):
        _write(target / full.name, clean.file(full))
    page = _start_page(manifest, links, unwritten, stale, bool(full))
    _write(target / "README.md", clean.text(page).encode())


def _destination(pack: Path, folder: str | Path) -> Path:
    folder = registry.plain_path(folder)
    if not folder.is_dir():
        raise ValueError(f"{folder} is not an existing folder")
    real = Path(os.path.realpath(folder))
    for inside, name in ((pack, "the pack"), (_packs(), "ragpack's own data")):
        if any(registry.same_path(p, inside) for p in (real, *real.parents)):
            raise ValueError(f"{folder} is inside {name}; choose another folder")
    return folder


def _publish(temp: Path, folder: Path, repo_name: str) -> Path:
    """Give the finished copy its name: <repo>-ragpack, then -2, -3; an existing name is never used."""
    longest = max(len(n) for n in _names(temp)) + 1
    base = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "-", repo_name).strip(" .")[:80] or "pack"
    n = 1
    while True:
        target = folder / (f"{base}-ragpack" + (f"-{n}" if n > 1 else ""))
        n += 1
        if os.path.lexists(_long(target)):
            continue
        if os.name == "nt" and len(str(target)) + longest > MAX_PATH:
            raise ValueError(f"the copy was not saved: its paths would be longer than {MAX_PATH} characters in {folder}; "
                             "choose a folder with a shorter path")
        try:
            _retry(lambda target=target: os.rename(temp, _long(target)))
            return target
        except OSError:
            if not os.path.lexists(_long(target)):  # otherwise another program took the name meanwhile
                raise


def _counts(pack: Path, manifest: dict) -> dict:
    documents = manifest["documents"]
    unwritten = [d for d in documents if d["status"] == "pending" or not _document(pack, d["id"])]
    return {"not_written": len(unwritten), "stale": sum(d["status"] == "stale" for d in documents if d not in unwritten)}


def _repo_path(pack: Path) -> str | None:
    try:
        return json.loads((pack / "repo_path.json").read_text(encoding="utf-8"))["path"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def copy(arg: str | Path, folder: str | Path, docs_only: bool = False) -> dict:
    """Save a clean copy of a pack in a new folder inside `folder`; an error leaves nothing behind."""
    pack = locate(arg)
    if _unfinished(pack) or not _manifest(pack):
        raise ValueError(f"{pack} is not a complete pack; there is nothing to copy")
    folder, pack = _destination(pack, folder), _long(pack)
    if not docs_only and not all(_own_file(pack, n) for n in ("codemap.json", "chunks.jsonl")):
        raise ValueError("the search data of this pack is incomplete; scan the repository again or copy the documents only")
    temp = _long(folder) / f".ragpack-{uuid.uuid4().hex[:12]}.tmp"
    try:
        with _held(pack):
            manifest, clean = load_manifest(pack), _Cleaner(_repo_path(pack))
            temp.mkdir()
            if docs_only:
                _copy_docs(pack, temp, clean, manifest)
            else:
                _copy_all(pack, temp, clean)
            counts = _counts(pack, manifest)
        result = {"files": len(_names(temp)), "bytes": _size(temp), **counts}
        return {"path": str(_publish(temp, folder, manifest["repo"]["name"])), **result}
    except BaseException as e:
        gone = not os.path.lexists(temp) or _remove_tree(temp)
        rest = "" if gone else f"; an incomplete copy is left in {registry.plain_path(temp)}"
        if isinstance(e, OSError) or rest:
            raise ValueError(f"the copy was not saved: {getattr(e, 'strerror', None) or e}{rest}")
        raise


# ---------- file manager ----------

def open_path(path: Path) -> None:
    """Open a folder in the file manager, or a file with its default program."""
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606 - a pack, a copy or a scanned file
    else:
        subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(path)], check=False)


def open_folder(arg: str | None = None) -> Path:
    """Show the data folder or a pack; no other folder is opened."""
    folder = Path(os.path.abspath(data_dir()))
    if arg is not None and not registry.same_path(arg, folder):
        folder = locate(arg)
    if not folder.is_dir():
        raise FileNotFoundError(f"{folder} does not exist yet; run 'ragpack scan' first")
    open_path(folder)
    return folder
