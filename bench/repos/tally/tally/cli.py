"""Command-line entry point for tally: add, report and export expenses."""

import argparse

from tally.export import to_csv
from tally.ledger import Ledger

DEFAULT_LEDGER = "ledger.json"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tally")
    parser.add_argument("--ledger", default=DEFAULT_LEDGER, help="path of the JSON ledger file")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add", help="record an expense")
    add.add_argument("amount", type=float)
    add.add_argument("category")
    add.add_argument("note", nargs="?", default="")
    sub.add_parser("report", help="print totals per category")
    export = sub.add_parser("export", help="write all entries to a CSV file")
    export.add_argument("path")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    ledger = Ledger.load(args.ledger)
    if args.command == "add":
        ledger.add_entry(args.amount, args.category, args.note)
        ledger.save(args.ledger)
    elif args.command == "report":
        for category, total in sorted(ledger.total_by_category().items()):
            print(f"{category}: {total:.2f}")
    else:
        to_csv(ledger.entries, args.path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
