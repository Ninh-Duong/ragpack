# Implementation Plan: Incremental scans and fast queries

**Branch**: `004-incremental-scan` | **Date**: 2026-12-23 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `specs/004-incremental-scan/spec.md`

## Summary

Make a scan one pass over the files: each file is read once, and that read yields its hash, binary check, redaction lines, line count and code-map entry; entries of unchanged files are reused from the previous pack. Security scanners run on a background thread during that pass and all stages share one deadline. gitleaks gets a temporary config that allowlists git-ignored directories. The index reuses vectors of unchanged chunk text and embeds in batches that stop at the deadline. The query path keeps a per-pack in-memory index (chunks, BM25 postings, normalised vectors) that the long-running MCP server reuses until the pack files change. MCP output becomes compact JSON and `get_codemap` is paginated. Pack format 1.1 → 1.2 (additive). No new dependency.

## Technical Context

**Language/Version**: Python ≥ 3.11

**Primary Dependencies**: unchanged (mcp 2.x, tree-sitter-language-pack 2.x, fastembed, numpy, keyring); stdlib `concurrent.futures`, `hashlib`, `tempfile`

**Storage**: pack folder files (`manifest.json`, `codemap.json`, `chunks.jsonl`, `vectors.npy`); query cache in memory only

**Testing**: pytest, offline; scanners, parser delays and the embedder faked

**Target Platform**: Windows 10+ and Linux

**Project Type**: library + CLI + MCP server

**Performance Goals**: rescan after one change < 50% of the first scan on 3,000 files; warm query p95 < 200 ms over 20,000 chunks; scan ≤ max(1.1 × budget, budget + 1 s)

**Constraints**: no new runtime dependency; functions ≤ 50 lines; no edits to `cli.py`, `settings.py`, `llm.py`, `app/` (another feature in progress); public names kept (`pack.scan` signature and summary keys, `pack.read_file`, `pack.write_doc`, `index.build`/`index.query` result shapes, `registry.*`)

**Scale/Scope**: 5 modules (`ingest.py`, `codemap.py`, `pack.py`, `security.py`, `index.py`, `mcp_server.py`), one bench script, 5 docs pages

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.* Constitution v1.1.0.

| Principle | Check | Result |
|---|---|---|
| I. Spec First | `specs/004-incremental-scan/` with spec, clarifications, plan, tasks before code | Pass |
| II. Local-first | No download, no new dependency; the bench generates its sample offline; caches stay on the machine (pack folder and process memory) | Pass |
| III. No secrets in packs | Redaction still runs on every file every scan (reuse covers only parse and embedding work); MCP output still passes `redact_value` before `json.dumps`; the query cache holds the already-redacted chunks | Pass |
| IV. Standard, reproducible output | Incremental and full scans produce the same code map and chunks (tested); format 1.2 documented, 1.0/1.1 load | Pass |
| V. Simplicity | Stdlib thread pool and hashes; no cache files beyond what the pack already stores (previous chunks + vectors are the embedding cache) | Pass |
| VI. Agent-first | Compact JSON saves agent tokens; paged code map keeps large results usable; `skipped_checks` says what the budget cut | Pass |
| Quality gates | English, offline tests for success and failure paths, docs updated in the same change, no local paths | Pass |

Re-check after design: Pass (Complexity Tracking empty).

## System Architecture & Data Flow

```mermaid
graph LR
  git[git ls-files] --> pass[file pass<br/>read once: sha256, binary,<br/>redaction hits, lines, code-map entry]
  old[(previous manifest + codemap)] -->|unchanged sha256| pass
  git --> ign[ignored dirs] --> sec
  subgraph thread[background thread]
    sec[security.scan<br/>gitleaks + allowlist config<br/>osv-scanner, semgrep]
  end
  dl{{one deadline}} -.-> pass
  dl -.-> sec
  dl -.-> idx
  pass --> merge[merge redactions<br/>builtin hits + scanner lines]
  sec --> merge
  merge --> man[manifest 1.2 + incremental]
  man --> idx[index.build<br/>reuse vectors by chunk-text sha256<br/>embed batches until deadline]
  idx --> files[(chunks.jsonl, vectors.npy)]
  files --> cache[query cache<br/>chunks, BM25 postings, unit vectors<br/>keyed by file stamps]
  cache --> q[query] --> out[MCP _out: redact_value → compact JSON]
```

### Design decisions

1. **One read per file (`ingest.py`, `pack.py`)**: `ingest.list_files(repo, profile, on_read=None)` checks name, size (stat) and profile limits first, then reads the bytes once, checks for NUL bytes in the first 8 KB and calls `on_read(path, data)` for kept files. A binary file past a profile limit is now reported with the limit reason (it is no longer read). `pack._FilePass` is the callback: sha256 of the bytes; text decoded like `read_text` (UTF-8 with replacement, universal newlines); `redact_text(text)` builtin hits; line count; code-map entry from `codemap.entry_from_text(path, text, parse)`. The text is dropped after the callback, so memory stays flat.
2. **Code-map reuse**: previous entries are used only when the previous manifest has the same `pack_format_version` and `ragpack_version`, the file hash is unchanged, and the entry has no `parsed: false`. `codemap.assemble(entries)` builds the modules (shared with `build_codemap`).
3. **Redaction merge**: `_merge_redactions(hits, lines, secret_findings)` reproduces `redact_text(text, flagged)` without re-reading: redacted lines = builtin hit lines ∪ scanner lines within the file; builtin findings are hits on lines no scanner flagged. Same output as before (tested against the old function's behaviour).
4. **One deadline (`pack.py`, `security.py`)**: `deadline = start + budget`. `security.scan(repo, checks, timeout, ignored=())` turns `timeout` into a deadline and gives each scanner the time left; under 1 s left → skipped "profile time budget exceeded"; `TimeoutExpired` → skipped "stopped at the profile time budget". `pack.scan` submits `_security` to a one-worker `ThreadPoolExecutor` before the file pass and joins it after. The file pass stops symbol parsing once the deadline passes and records `codemap-symbols` in `skipped_checks` with the count. The index stage is skipped when the deadline has passed; `index.build(pack, deadline=None)` embeds in batches of 256 and stops between batches.
5. **gitleaks allowlist (`security.py`, `ingest.py`)**: `ingest.ignored_dirs(repo)` = `git ls-files -o -i --exclude-standard --directory -z` entries ending in `/`. `run_gitleaks(exe, repo, timeout, ignored=())` writes a temporary TOML: `[extend] useDefault = true` (or `path = '''<repo>/.gitleaks.toml'''` when the repository has one) and `[[allowlists]] paths = ['''^(?:\./)?<dir>(?:[/\\]|$)''', …]` (at most 1,000 directories), runs `gitleaks dir . -c <tmp>` with `cwd=repo` so paths are relative, and deletes the file. Measured: an ignored folder of 3,000 files took gitleaks 4.6 s, with the allowlist 15 ms (research R3).
6. **Embedding reuse (`index.py`)**: before writing the new chunks, `_previous_vectors(pack)` maps `sha256(chunk text)` → vector from the previous `chunks.jsonl` and `vectors.npy` when the manifest's `embedding_model` equals `EMBED_MODEL` and the row count matches. `pack.scan` carries `embedding_model` over from the previous manifest so the check works. No new cache file: the previous index is the cache.
7. **Query cache (`index.py`)**: `_searcher(pack)` returns `{chunks, postings {term: [(i, tf)]}, lengths, avg, unit vectors}` cached per resolved pack path, keyed by `(mtime_ns, size)` of `chunks.jsonl` and `vectors.npy`; at most 8 entries (oldest dropped). The stale-document set is cached separately, keyed by the manifest stamp. BM25 scores only documents in the postings of query terms; ties ordered as before (`(score, index)` descending). `bm25_rank(question, docs)` stays public and uses the same scorer.
8. **MCP (`mcp_server.py`)**: `_out` = `json.dumps(redact_value(obj), separators=(",", ":"))` (strings still redacted and returned as is). `get_codemap(pack, module=None, offset=0, limit=200)` returns `{items, total, offset, next_offset}`; `limit` clamped to 1..1,000.
9. **Format 1.2 (`pack.py`)**: `PACK_FORMAT_VERSION = "1.2"`; manifest `incremental`; code-map `parsed: false`. Readers use `.get` defaults.

## Data Models & Interface Contracts

See [data-model.md](data-model.md) and [contracts/](contracts/). Summary:

- Manifest: `+ incremental {files_parsed, files_reused, chunks_embedded, chunks_reused}`; `pack_format_version: "1.2"`
- Code-map file entry: `+ parsed: false` (only when symbols were skipped)
- `index.build(pack, deadline=None)` → `{chunks, vector_search, embedded, reused}` (additions)
- `security.scan(repo, checks, timeout, ignored=())`; `ingest.list_files(repo, profile, on_read=None)`; `ingest.ignored_dirs(repo)`
- MCP `get_codemap`: `offset`, `limit` parameters; paged object result; all MCP results compact JSON

## Project Structure

### Documentation (this feature)

```text
specs/004-incremental-scan/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/mcp-tools.md
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
src/ragpack/
├── ingest.py      # on_read callback (one read), ignored_dirs
├── codemap.py     # entry_from_text(parse), assemble
├── pack.py        # _FilePass, _merge_redactions, deadline, background security, format 1.2
├── security.py    # deadline across scanners, gitleaks allowlist config, cwd=repo
├── index.py       # vector reuse, batched embedding with deadline, query cache, postings BM25
└── mcp_server.py  # compact _out, paged get_codemap
scripts/bench_scan.py   # synthetic sample + timings (not run by tests)
tests/test_incremental.py (new), tests/test_security.py, tests/test_pack.py, tests/test_local_paths.py
docs/{pack-format,scan-profiles,retrieval,mcp-tools,architecture}.md
```

**Structure Decision**: single project, no new module: each change sits in the module that owns the stage.

## Phased Implementation Strategy

1. **Setup**: baseline tests and bench "before" numbers (research.md).
2. **US1** (P1): tests for one read, reuse, equality, embedding reuse, format 1.2 → `ingest`, `codemap`, `pack`, `index` build.
3. **US2** (P2): tests for shared deadline, background scanners, budget bound, gitleaks allowlist → `security`, `pack`, `index` batches.
4. **US3** (P2): tests for cached query equality, invalidation, 20k p95, compact output, paging → `index` query cache, `mcp_server`.
5. **Polish**: docs, bench "after", function-length check, convergence.

## Risks & Mitigation

| Risk | Mitigation |
|---|---|
| Reused entries hide a code-map change made by a new ragpack release | Reuse requires the same `ragpack_version` and format |
| A file's stamp unchanged after a rewrite (same size, same mtime tick) keeps a stale query cache | Stamps use `mtime_ns` plus size; `index.build` always rewrites both files; documented |
| Background thread and monkeypatched tests | Scanners are subprocesses; the thread only calls `security.scan`; tests fake `subprocess.run` globally |
| Allowlist regex skips a real folder with the same name deeper in the tree | Patterns are anchored at the repository root (gitleaks runs with `cwd=repo` on `.`) |
| Budget overrun from mandatory hashing and redaction | Documented; measured on the sample; parse and embed work stop at the deadline |
| Changed tie order in BM25 | Same `(score, index)` ordering; test against the previous brute-force scorer |

## Complexity Tracking

None.
