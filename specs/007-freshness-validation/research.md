# Research: feature 007

## R1 Baseline

- Test suite before the feature: 190 passed (about 2.5 minutes on the development machine).
- Pre-feature freshness: `_documents` marks a written document stale when any file in its manifest `citations` (paths only) has a different sha256, or, for module documents, when a module file changed. Line numbers in citations are never revisited, so a citation drifts silently when lines are inserted above it. Nothing compares a pack with the working tree between scans.
- Pre-feature `write_doc` checks citation targets and line bounds only; Mermaid blocks and the relation between a sentence and its cited lines are not checked.

## R2 Decisions

- **Hash input**: redacted lines rather than raw bytes, so a stored hash never derives from a secret value; whitespace collapsed per line so re-indentation alone does not make a document stale. Sixteen hex characters (64 bits) make an accidental match between different ranges negligible for this use.
- **Where texts come from on rescan**: the feature 004 file pass already decodes each file once; keeping the decoded text only for files that are both changed and cited by an anchor keeps the one-read rule and bounds memory to those files.
- **Nearest match**: when moved content appears more than once (duplicated blocks), the start nearest the old start is the most likely intended location and is deterministic.
- **Mermaid without a parser**: the real parser is JavaScript (the desktop app bundles `mermaid`), and ragpack stays Python-only. A lexical validator catches the failure modes seen in agent output (misspelled diagram type, unclosed node label, stray quote) while leaving every legitimate syntax to warnings at most.
- **Which Mermaid findings reject**: only certain breakage (no diagram, unknown type, and in `graph`/`flowchart` an odd quote count or unbalanced brackets on a line). `classDiagram`/`stateDiagram` open `{` on one line and close it later, `erDiagram` uses `{` in cardinality marks, and free text in `sequenceDiagram`, `gantt` or `mindmap` can hold any character, so bracket and quote counts there are warnings.
- **Support check**: lexical overlap of content words (same tokenizer and stemming as BM25 search, plus prefix matches of four or more characters such as `config`/`configuration`). Path name parts count as support, because honest sentences often name the file they cite. Sentences with fewer than two content words are not judged.

## R3 Results

- Test suite after the feature: 236 passed (46 new: 20 in tests/test_freshness.py, 25 in tests/test_validate.py, 1 redaction reference).
- Every Mermaid diagram in `docs/` and the generated `tree.md` diagram validate without errors.
- The rescan keeps one read per file with anchored documents and a changed cited file (tested by counting opens).
- No timing change is expected for scans: anchor checks hash only the cited ranges of changed watched files; `find_range` is linear in the file length per moved anchor.
