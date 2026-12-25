"""Atomic, locked JSON files: no reader sees a partial file and no concurrent update is lost.

A sibling `<name>.lock` file is locked with the standard library (msvcrt on Windows, fcntl elsewhere),
together with a per-path thread lock, because MCP tools run on worker threads and the desktop app
or another agent may write the same pack from another process.
"""

import contextlib
import json
import os
import threading
import time
from pathlib import Path

LOCK_TIMEOUT = 10.0
_POLL = 0.05
_guard = threading.Lock()
_thread_locks: dict[str, threading.Lock] = {}


def _thread_lock(path: Path) -> threading.Lock:
    with _guard:
        return _thread_locks.setdefault(str(path.resolve()).lower(), threading.Lock())


def _try_os_lock(fh) -> bool:
    try:
        if os.name == "nt":
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _os_unlock(fh) -> None:
    if os.name == "nt":
        import msvcrt
        fh.seek(0)
        msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


class LockedError(TimeoutError):
    """Another thread or process holds the lock."""


@contextlib.contextmanager
def locked(path: Path, timeout: float | None = None):
    """Hold the lock for `path` (threads and processes); raise LockedError after `timeout` seconds
    (default LOCK_TIMEOUT; 0 gives up at once). The system releases it when the process dies."""
    path = Path(path)
    timeout = LOCK_TIMEOUT if timeout is None else timeout
    deadline = time.monotonic() + timeout
    tlock = _thread_lock(path)
    if not tlock.acquire(timeout=timeout):
        raise LockedError(f"{path.name} is locked by another writer; nothing was changed")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path.with_name(path.name + ".lock"), "a+b") as fh:
            while not _try_os_lock(fh):
                if time.monotonic() >= deadline:
                    raise LockedError(f"{path.name} is locked by another process; nothing was changed")
                time.sleep(_POLL)
            try:
                yield
            finally:
                _os_unlock(fh)
    finally:
        tlock.release()


def write_json(path: Path, data, indent: int | None = 2) -> None:
    """Write through a temporary file and os.replace, so the file is always old or new, never partial."""
    path = Path(path)
    text = json.dumps(data, indent=indent)  # fails before anything is written
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        _retry(lambda: os.replace(tmp, path))
    finally:
        tmp.unlink(missing_ok=True)


def _retry(action):
    """Windows refuses to replace or open a file another handle is replacing; retry until LOCK_TIMEOUT."""
    deadline = time.monotonic() + LOCK_TIMEOUT
    while True:
        try:
            return action()
        except PermissionError:
            if time.monotonic() > deadline:
                raise
            time.sleep(_POLL)


def read_json(path: Path, default=None):
    path = Path(path)
    return _retry(lambda: json.loads(path.read_text(encoding="utf-8"))) if path.is_file() else default


def update_json(path: Path, change, default=None, indent: int | None = 2):
    """Locked read-modify-write: `change(data)` returns the new data, which is written and returned."""
    with locked(path):
        data = change(read_json(path, default))
        write_json(path, data, indent)
        return data
