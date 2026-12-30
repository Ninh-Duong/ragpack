# Research: Pack quality benchmark

## R1. Baseline
- Master at the start of this feature: `uv run ruff check` clean; `uv run pytest -q` → 125 passed.

## R2. Samples: committed files, copied into temporary git repositories
- **Decision**: three original samples as plain files under `bench/repos/` (`tally` Python CLI, `shortlink` TypeScript HTTP service, `ratelimit` Go library with a command), 20 files in total; each run copies them and commits with a fixed identity and date.
- **Rationale**: reviewable, license-safe (written for this repository), and `scan` needs a git repository; a nested `.git` cannot be committed.
- **Alternatives**: a generator script (harder to read and review); real open-source repositories (licensing, size, drift).

## R3. Deterministic judge for the SC-004-style score
- **Decision**: answer terms per question; supported = every term in the top-5 text. Score = citation match and supported, as `eval_record` counts.
- **Rationale**: no model call (Constitution: tests offline; spec FR-009) and stable across runs.
- **Limit**: it measures whether the right text is retrieved, not whether an agent would answer correctly from it. The model-judged self-evaluation (`eval_check`/`eval_record`) stays the measure for real packs.

## R4. Two modes without a retrieval option
- **Decision**: measure hybrid with `index.query` while `vectors.npy` exists, then delete it and measure again (keyword-only).
- **Rationale**: `index.query` already falls back to BM25 alone when vectors are missing, so both modes run the shipped code path; no change to `index.py`, which another feature is editing.

## R5. Existence Ratio
- **Decision**: entities are inline code spans shaped like identifiers or paths (commands with spaces, flags and ALL-CAPS constants are skipped, fenced blocks ignored); an entity exists when it is a symbol, file path, path part, file stem or module in the code map, or when its last dotted part is.
- **Finding**: the code map lists functions, classes and methods but not Go struct types, so `Bucket` in the `ratelimit` documents counts as missing although it exists. The ratio is a lower bound wherever symbol extraction is incomplete; without parsers it falls sharply (0.514 vs 0.946 below), so reports carry the symbol count.

## R6. Scanners excluded
- **Decision**: a `bench` profile derived from `quick` with no scanner checks, registered at run time by `bench.py`.
- **Rationale**: scanner availability differs per machine and changes the security document, which is indexed. Redaction still runs.
- **Finding**: the first draft of `ratelimit/bucket.go` contained the Go struct literal `tokens: capacity,`; the built-in `generic-secret` rule redacted that line, because a bare lowercase word followed by a comma is not in the reference exclusions of `redact._REFERENCE` (`[a-z]+` matches only without the comma). The false positive also added a security finding citing `bucket.go`, which changed rankings. The sample now uses a field named `level`; the rule itself is left unchanged here (out of scope) and is reported as a follow-up.

## R7. Measurement (first release run)

Environment: Windows 11, AMD64 CPU, Python 3.12.10, fastembed 0.10.0, onnxruntime 1.32.0, the bundled `BAAI/bge-small-en-v1.5` model and tree-sitter parsers from a filled `assets/` folder passed with `RAGPACK_ASSETS` at run time. 3 samples, 24 questions, k = 5, 28 symbols. Two runs gave byte-identical reports (SC-001).

| Overall (24 questions) | Recall@1 | Recall@3 | Recall@5 | MRR | Citation match | Score (SC-004 style) |
|---|---|---|---|---|---|---|
| BM25 only | 0.618 | 0.896 | 1.000 | 0.830 | 1.000 | 0.958 |
| Hybrid (BM25 + vectors, RRF) | 0.736 | 0.938 | 1.000 | 0.903 | 1.000 | 1.000 |

| Sample | Mode | Recall@1 | Recall@3 | MRR | Score |
|---|---|---|---|---|---|
| ratelimit (Go) | BM25 | 0.812 | 1.000 | 0.938 | 1.000 |
| ratelimit (Go) | Hybrid | 0.875 | 1.000 | 1.000 | 1.000 |
| shortlink (TypeScript) | BM25 | 0.604 | 0.938 | 0.854 | 1.000 |
| shortlink (TypeScript) | Hybrid | 0.833 | 0.938 | 1.000 | 1.000 |
| tally (Python) | BM25 | 0.438 | 0.750 | 0.698 | 0.875 |
| tally (Python) | Hybrid | 0.500 | 0.875 | 0.708 | 1.000 |

Existence Ratio of the reference documents: 0.946 (35 of 37 entities; missing: `Bucket` twice, see R5). Without parsers: 0.514.

Without the model (same samples, only the Python parser from the default cache, 12 symbols): BM25 overall Recall@1 0.514, Recall@3 0.896, MRR 0.788, score 0.958; hybrid reported as skipped.

Cost of vector search: the model folder is 65 MB; the full benchmark took about 60 s with the model and about 22 s without (each sample is indexed twice and every question is embedded), on the machine above.

## R8. Decision record: keep vector search?

- **Context**: Constitution v1.1.0 Principle II requires the local ONNX embedding model to be bundled, and FR-009 of feature 001 specifies hybrid search. The user asked whether vector search earns its cost (65 MB model, fastembed, numpy, onnxruntime, indexing time).
- **Evidence**: hybrid is better or equal on every metric for every sample. Overall it raises Recall@1 by 0.118 (about 3 more questions with the evidence at rank 1), MRR by 0.073 and the SC-004-style score from 0.958 to 1.000 (one more supported question). Both modes find the evidence in the top 5 for every question.
- **Limits**: the samples are tiny (27 to 29 chunks per pack), so the top 5 covers about a sixth of the corpus and Recall@5 saturates; 24 questions means one question moves a mean by 0.042. The gain is real in ranking quality but measured with low statistical power; it says nothing yet about large repositories, where keyword search has more distractors and vectors more room to help or hurt.
- **Decision**: keep hybrid search and the bundled model. This feature does not change Principle II, any dependency or retrieval.
- **Recommendation for the user**: keep vector search for now; the benchmark shows a consistent top-rank gain and no regression. Before any release that reconsiders it, grow the benchmark (at least one sample of a few hundred files and 50+ questions, more paraphrased questions) and compare Recall@1/MRR again. Dropping vector search would need a constitution amendment to Principle II, decided by the user, not by an agent.
- **Follow-ups**: (1) `generic-secret` false positive on `name: word,` (R6); (2) Go struct and interface types missing from the code map (R5); (3) SC-004 can now be marked as measured: 1.000 hybrid / 0.958 keyword-only on the benchmark, above the 80% baseline, with the R3 limit.
