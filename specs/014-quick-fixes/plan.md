# Implementation Plan: Quick fixes after a repository review

**Branch**: `014-quick-fixes` | **Date**: 2026-12-28 | **Spec**: [spec.md](spec.md)

**Status**: Approved by the user on 2026-12-28

## Constitution Check

Constitution v1.1.0.

- **I**: spec before code.
- **II**: the INT8 model is made at build time; nothing is downloaded at run time.
- **III**: redaction is unchanged; the SBOM still passes `_clean`.
- **IV**: `sbom.cdx.json` stays valid CycloneDX 1.5, sorted, without a random serial number.
- **V**: no run-time dependency and no new module.
- **VI**: `llms.txt` tells an agent which document to open.

## Design Decisions

1. **One osv-scanner run.** `run_osv` adds `--all-packages`. `exports.sbom` builds the document from the packages of that result instead of starting the scanner.
2. **Reuse.** The manifest stores one hash of the scanner, the database and the relevant files. When it matches, the osv-scanner rows of `findings.json` and `sbom.cdx.json` are kept, so no cache file is needed. The rule names what is safe to ignore (source code and Markdown), so an unknown package file leads to a run, not to a missed one.
3. **Fingerprint.** Add `git diff HEAD` to the hash, and size and modification time of untracked files. Packs scanned before show "changed" once.
4. **Partial vectors.** Missing rows are zeros in `vectors.npy`. Ranking and reuse skip zero rows.
5. **Move.** Checks first, then rename the pack folder, then write `repo_path.json` and `repos.json`, under the run lock. A failure after the rename undoes it.
6. **Links.** One click handler for every link in a document. Web links go through a sidecar command that accepts only `http` and `https` and uses the standard library `webbrowser`. `marked` escapes raw HTML.
7. **Roles.** `role()` also gets the file size. `_relevant_files` drops `generated` and `data`; `_context` names them with its existing "left out" text.
8. **INT8.** `scripts/fetch_assets.py` quantizes the downloaded model with onnxruntime. The manifest identity is separate from the name that loads the model.
9. **Tests.** CI uses `-n auto`; locally `uv run pytest -n 8`. Not a default option, so one test still runs without workers.

## Order

T1 first. T2, T3, T5 and T7 touch different parts and can run in parallel. T4 comes before T6 (same file). T8 last.
