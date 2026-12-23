# tally

A tiny command-line expense tracker. Entries are stored in a local JSON ledger file.

## Install

    pip install -e .

## Use

    tally add 12.50 food "lunch"
    tally report
    tally export expenses.csv

Pass `--ledger <file>` to use another ledger file (default `ledger.json`).
Run the tests with `pytest`.
