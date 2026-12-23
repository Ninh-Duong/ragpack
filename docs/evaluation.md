# Self-evaluation

ragpack measures how well a pack answers questions about its repository.

1. A model writes questions from the **source code** (not from the pack), each with a reference answer and evidence citations.
2. `eval_check` retrieves the top 5 chunks per question; `citation_match` is true when a retrieved chunk cites one of the evidence files.
3. A model judges whether the retrieved text supports the reference answer; `eval_record` stores the verdicts.
4. Score = questions with a citation match **and** a `supported` verdict, divided by all questions. The report is `eval/report.json`.

With an agent: call `eval_check(pack, items)`, read each item's retrieved `context`, then `eval_record(pack, verdicts)`.
With your own model: `ragpack eval <pack> --provider claude --questions 20`.

The 80% target (spec SC-004) is the baseline; the benchmark below measures it on fixed sample repositories.

## Benchmark (per release)

Self-evaluation needs a model, so its numbers move between runs. The benchmark is fixed and offline, for comparing releases:

```sh
uv run python -m ragpack.bench                                    # print the JSON report
RAGPACK_ASSETS=<assets folder> uv run python -m ragpack.bench --out report.json
```

- **Inputs** (committed in `bench/`): three tiny original sample repositories in `bench/repos/` (Python, TypeScript, Go) and one case file per sample in `bench/cases/` with reference documents and questions, each question listing its evidence files and answer terms.
- **Run**: each sample is copied to a temporary folder and committed with a fixed author and date, scanned with the `bench` profile (`quick` without scanners, so installed tools do not change the result), the reference documents are written with `write_doc`, and the index is built. Every question is asked with hybrid search, then the vector file is deleted and it is asked again with keyword-only (BM25) search. Nothing is written outside the temporary folder (the data directory is redirected), and no model is called.
- **Metrics** per sample and overall (mean over questions):

| Metric | Meaning |
|---|---|
| `recall@1`, `recall@3`, `recall@5` | share of a question's evidence files cited by the top k hits |
| `mrr` | 1 / rank of the first hit citing an evidence file (0 if none in the top 10) |
| `citation_match` | an evidence file is cited in the top 5 (as in `eval_check`) |
| `score` | SC-004 style: citation match **and** every answer term in the top-5 text (a deterministic stand-in for the model judge) |
| `existence.ratio` | code names in written documents (inline code spans shaped like identifiers or paths) that exist in the code map as a symbol, file, folder, file stem or module; `missing` lists the others; null when a pack names none |

- **Hybrid skipped**: without the embedding model the report has `"hybrid": {"skipped": "embedding model not installed"}`. `environment` records whether vectors were used and the symbol count; compare runs only with the same assets (parsers change file chunks and the Existence Ratio).

First measurement (feature 006, bundled model and parsers, 24 questions): hybrid Recall@1 0.736, MRR 0.903, score 1.000; keyword-only Recall@1 0.618, MRR 0.830, score 0.958; Recall@5 1.000 in both; Existence Ratio 0.946. The decision record on vector search is in `specs/006-pack-benchmark/research.md`.

To add a sample: put a few original files in `bench/repos/<name>/` (no secrets, no third-party code), write `bench/cases/<name>.json`, and run `uv run pytest tests/test_bench.py`, which checks every citation and evidence path.
