"""How far a run is: finished work as a percentage that never falls, sent as progress events.

Events hold only relative paths, document ids, counts and fixed steps: never file content, prompts or answers.
"""

import threading
import time

SHARES = {"files": 40, "checks": 30, "vectors": 30}  # parts of a scan, in percent
PARTS = {"sent": 0.1, "receiving": 0.2, "checking": 0.8, "written": 1.0, "failed": 1.0, "skipped": 1.0}  # of a document
INTERVAL = 0.2  # seconds between counted events of one stage


class Progress:
    """Percentage of one run, from any thread. Without `emit` nothing happens."""

    def __init__(self, emit=None, documents: bool = False, scan: bool = True):
        self.emit = emit
        self.check_count = self.document_count = 0  # set before the first event about a check or a document
        write = (30, 97) if scan else (0, 97)
        self._ranges = {"scan": (0, 30 if documents else 100), "write": write, "index": (97, 100)}
        self._last_stage = "index" if documents or not scan else "scan"
        self._scan = {"files": 0.0, "vectors": 0.0}
        self._checks: set[str] = set()
        self._documents: dict[str, float] = {}
        self._percent, self._sent_at = 0, {}
        self._lock = threading.Lock()  # held while sending, so the percentages also arrive in order

    def scan(self, item: str, step: str, done: int | None = None, total: int | None = None) -> None:
        with self._lock:
            ended = step in ("ok", "skipped", "reused")
            if item not in self._scan:
                self._checks.update([item] if ended else [])
            else:
                self._scan[item] = 1.0 if ended else max(self._scan[item], (done or 0) / (total or 1))
            parts = {**self._scan, "checks": len(self._checks) / (self.check_count or 1)}
            self._send("scan", item, step, done, total, sum(SHARES[k] * min(v, 1) for k, v in parts.items()) / 100)

    def write(self, item: str, step: str, done: int | None = None, total: int | None = None) -> None:
        """`done` and `total` count the files of the prompt; how many documents there are is `document_count`."""
        with self._lock:
            self._documents[item] = max(self._documents.get(item, 0.0), PARTS.get(step, 0.0))
            self._send("write", item, step, done, total, sum(self._documents.values()) / (self.document_count or 1))

    def index(self, done: int, total: int) -> None:
        with self._lock:
            self._send("index", "vectors", "running", done, total, done / (total or 1))

    def finish(self) -> None:
        """Send 100. Only for a run in which everything succeeded."""
        with self._lock:
            self._send(self._last_stage, "vectors", "ok", None, None, 1.0, most=100)

    def _send(self, stage: str, item: str, step: str, done, total, part: float, most: int = 99) -> None:
        if not self.emit or self._percent == 100:
            return
        low, high = self._ranges[stage]
        # Rounded first: a sum of parts such as 29.999999 is a finished stage.
        self._percent = max(self._percent, min(most, int(round(low + (high - low) * min(part, 1.0), 6))))
        if step in ("reading", "running") and done is not None:
            if time.monotonic() - self._sent_at.get(stage, -INTERVAL) < INTERVAL:
                return
            self._sent_at[stage] = time.monotonic()
        self.emit({"event": "progress", "stage": stage, "item": item, "step": step, "done": done, "total": total,
                   "percent": self._percent})
