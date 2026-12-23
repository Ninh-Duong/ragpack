"""CSV export of ledger entries."""

import csv


def to_csv(entries, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["day", "category", "amount", "note"])
        for e in entries:
            writer.writerow([e.day, e.category, f"{e.amount:.2f}", e.note])
    return len(entries)
