"""Ledger of expense entries kept in a JSON file."""

import json
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path


@dataclass
class Entry:
    amount: float
    category: str
    note: str = ""
    day: str = field(default_factory=lambda: date.today().isoformat())


class Ledger:
    def __init__(self, entries=None):
        self.entries = list(entries or [])

    @classmethod
    def load(cls, path):
        p = Path(path)
        if not p.is_file():
            return cls()
        return cls(Entry(**item) for item in json.loads(p.read_text(encoding="utf-8")))

    def save(self, path):
        data = [asdict(e) for e in self.entries]
        Path(path).write_text(json.dumps(data, indent=2), encoding="utf-8")

    def add_entry(self, amount, category, note=""):
        if amount <= 0:
            raise ValueError("amount must be positive")
        entry = Entry(amount, category.lower(), note)
        self.entries.append(entry)
        return entry

    def total_by_category(self):
        totals = {}
        for e in self.entries:
            totals[e.category] = totals.get(e.category, 0.0) + e.amount
        return totals
