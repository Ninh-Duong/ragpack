# Implementation Plan: Pack quality benchmark

**Branch**: `006-pack-benchmark` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/006-pack-benchmark/spec.md`

## Summary

Add committed sample repositories and case files under `bench/`, and one new module `src/ragpack/bench.py` that turns them into packs through the normal scan, `write_doc` and index path, then measures retrieval for keyword-only and hybrid search plus the Existence Ratio. No shared module changes: keyword-only search is measured by deleting the temporary pack's `vectors.npy`, which makes `index.query` fall back to BM25 exactly as it does without the model.

## Technical Context

**Language/Version**: Python ≥ 3.11

**Primary Dependencies**: none new; uses `ragpack.pack`, `ragpack.index`, `ragpack.profiles`

**Storage**: temporary folders only; optional JSON report file

**Testing**: pytest, offline, keyword-only; `index.embed` mocked for the hybrid path

**Target Platform**: Windows and Linux development machines

**Project Type**: development module of the library (`uv run python -m ragpack.bench`)

**Performance Goals**: full run < 2 minutes with the model (NFR-001)

**Constraints**: functions ≤ 50 lines; no absolute paths in reports or tracked files; parallel agents edit `index.py`, `pack.py`, `codemap.py`, `cli.py`, so this feature touches none of them

**Scale/Scope**: 3 samples (~15 files), 3 case files, ~24 questions; one ~200-line module

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.* Constitution v1.1.0.

| Principle | Check | Result |
|---|---|---|
| I. Spec First | `specs/006-pack-benchmark/` with spec, clarifications, plan, tasks before code | Pass |
| II. Local-first | Offline, no download; vector search and its bundled model are kept; the decision record only recommends | Pass |
| III. No secrets in packs | Samples contain no secret-shaped literals; redaction still runs during the benchmark scan | Pass |
| IV. Standard, reproducible output | Fixed author/date commits, fixed documents and questions; reports are deterministic | Pass |
| V. Simplicity | One module, stdlib only, no retrieval option added | Pass |
| VI. Agent-first | Report is JSON; Existence Ratio targets agent trust in names | Pass |
| Quality gates | Implements "pack quality is measured"; English; offline tests; docs updated | Pass |

Re-check after design: Pass (Complexity Tracking empty).

## System Architecture & Data Flow

```mermaid
graph LR
  samples[(bench/repos/name)] --> copy[copy to temp + git commit<br/>fixed author and date]
  copy --> scan[pack.scan<br/>profile without scanners]
  cases[(bench/cases/name.json)] --> wd[pack.write_doc<br/>reference documents]
  scan --> wd --> build[index.build]
  build --> hy[hybrid: index.query]
  hy --> drop[delete vectors.npy]
  drop --> bm[bm25: index.query]
  cases --> m[metrics: recall@k, MRR, score]
  hy --> m
  bm --> m
  build --> ex[existence ratio<br/>docs vs codemap]
  m --> rep[JSON report]
  ex --> rep
```

### Design decisions

1. **Samples as plain files** (`bench/repos/<name>/`): copied with `shutil.copytree` into a temp folder, then `git init`, `add -A`, `commit` with `GIT_AUTHOR_DATE`/`GIT_COMMITTER_DATE` fixed and a fixed author, so the commit hash is stable.
2. **No scanners**: a `bench` profile derived from `quick` with `checks: []` is registered in `profiles.PROFILES` at run time inside `bench.py` (`setdefault`), so scans do not depend on installed tools.
3. **Two modes without touching retrieval**: run all questions with `index.query(pack, q, k=10)`; if `vectors.npy` exists that is hybrid. Then delete `vectors.npy` and run again: that is the keyword-only path `query` uses when the model is missing. If `vectors.npy` was never written, hybrid is `{"skipped": "embedding model not installed"}`.
4. **Metrics** (pure functions over hit lists): `recall_at(hits, evidence, k)`, `reciprocal_rank(hits, evidence)`, `supported(hits, terms, k)`; aggregated as macro means rounded to 3 decimals.
5. **Existence Ratio**: entities are inline code spans matching `^[A-Za-z_][\w./-]*(\(\))?$` (trailing `()` stripped); known names are symbol names, file paths, file names, stems and module names from `codemap.json`. Documents `tree` and `security` are skipped (generated, not written).
6. **Report**: `{"environment": {...}, "repos": {name: {"bm25": m, "hybrid": m, "existence": e}}, "overall": {...}}`; environment holds `vector_search`, `embedding_model`, `symbols` count and question count, never paths. `--out` writes it; the default prints it.
7. **Validation**: before measuring, every evidence file must be a scanned file; a failed `write_doc` raises with the document id and errors.

## Project Structure

```text
bench/
├── README.md                 # what the samples are, how to add one
├── repos/{tally,shortlink,ratelimit}/
└── cases/{tally,shortlink,ratelimit}.json
src/ragpack/bench.py          # new
tests/test_bench.py           # new
docs/evaluation.md            # updated
specs/006-pack-benchmark/     # this feature
```

## Risks

- Sample Python files are linted by ruff: they must be clean.
- `bench/` must never contain anything resembling a local path (tests/test_local_paths.py).

## Complexity Tracking

None.
