# Freshness and validation

ragpack keeps written documents tied to the exact lines they cite, moves citations along when those lines move, tells you in CI when the pack no longer matches the code, and checks diagrams and citations when a document is written.

## Freshness per cited range

When `write_doc` saves a document, it stores an **anchor** for every citation with a line range: a 16-character hash (sha256) of the cited lines of the secret-redacted file text, with whitespace collapsed on each line. Anchors live in the document frontmatter and its manifest entry (`anchors`). A whole-file citation (`[path]`) has a `null` anchor.

On rescan:

| What happened to a cited range | Result |
|---|---|
| File unchanged, or changed elsewhere | document stays `written` |
| Same content found at other lines of the file (lines inserted or removed above it) | citation **re-anchored**: the body, `citations` and `anchors` of the document and the manifest entry get the new line numbers; the document stays `written` |
| Content changed, range now past the end of the file, or file removed | document `stale`; the citation is listed in the manifest entry's `stale_citations` |

- When moved content appears more than once, the place nearest the old start wins.
- A whole-file citation goes stale when its file changes (file-level freshness).
- `modules/<name>` documents also go stale when a file of the module is added, removed or changed.
- A stale document stays stale until it is rewritten; rewriting stores new anchors.
- Documents written before pack format 1.3 have no anchors and keep file-level freshness (any change to a cited file).
- Hashes come from redacted text, so a change inside a redacted secret line is not noticed, and no hash is derived from a secret value.
- The rescan still reads each file once: the text of a changed file cited by an anchor is kept from that read until its anchors are checked.

### Packs from an older format

A new pack format can hide other lines than the old one, and anchors are hashes of redacted text. So that a document does not go stale only because of new rules:

- For an unchanged file, ragpack also computes the hash as the old rules would have. When it matches the anchor, the cited lines are proven to be the same: `ragpack check` calls them fresh, and the next scan stores the new hash.
- Any other anchor is compared as usual, and citations that are already stale keep their hash.
- In a changed file, an anchor over lines the old pack had hidden is compared at its own lines only. It is never searched for elsewhere, because hidden lines look alike, so such a document can go stale when lines moved.

## `ragpack check`

```sh
ragpack check <pack-or-repo> [--exit-code] [--json]
```

Compares the pack with the repository as it is now, without rescanning, and reports:

- **stale** documents, with reasons: marked stale by the last scan; `<citation>: cited lines changed` (anchored range); `<citation>: file changed since the last scan` (whole-file or pre-1.3 citation); `module file <path> changed or removed since the last scan`.
- **broken citations**: the file is no longer in the scanned repository or missing on disk, or the cited lines are outside the file.
- **moved citations**: the cited content is now at other lines (`now`); the next scan re-anchors them. Moves alone do not fail the check.

Exit code 0 when the run completes; with `--exit-code`, 1 when any document is stale or any citation is broken. Unknown packs and other errors keep the usual codes (1 user error, 2 internal failure). The output names documents, citations and reasons only; it never prints file content.

`--json` prints one object:

```json
{"ok": false, "documents": 6, "fresh": 5,
 "stale": [{"doc_id": "ops", "reasons": ["Makefile:6-7: cited lines changed"]}],
 "broken_citations": [],
 "moved_citations": [{"doc_id": "overview", "citation": "README.md:3-4", "now": "README.md:5-6"}]}
```

Files added since the last scan are seen only after a rescan, so a CI job scans first:

```sh
ragpack scan . --profile quick --no-generate
ragpack check . --exit-code
```

## Checks in `write_doc`

### Mermaid diagrams

Every fenced ```` ```mermaid ```` block is checked. A leading `---` frontmatter block and `%%` comments or directives are skipped.

Errors (the document is **not saved**; the messages are in `diagram_errors` and in `citation_errors`):

- an empty block;
- a first statement that is not a known diagram type (`graph`, `flowchart`, `sequenceDiagram`, `classDiagram`, `stateDiagram`, `erDiagram`, `journey`, `gantt`, `pie`, `mindmap`, `timeline`, `gitGraph`, `C4Context`, ...);
- in `graph` and `flowchart` diagrams, a line with an odd number of double quotes or unbalanced `()`, `[]` or `{}` (quoted text ignored; asymmetric nodes such as `A>label]` are understood).

Warnings (`diagram_warnings`, the document is saved):

- an odd number of double quotes or unbalanced `()`/`[]` on a line of another diagram type (their free text can hold any character; `{}` is not counted because class, state and ER diagrams use it across lines and in cardinality marks);
- a node label that looks like a repository path (contains `/` and ends with `/` or a file extension) but is neither a scanned file nor a folder of one. HTML tags such as `<br/>` and URLs are ignored.

A node written as `a[src/app/main.py]` is also read as a citation by the citation check (square brackets), so a path that was not scanned is a citation error there; `a(src/app/main.py)` is checked only as a node path.

### Claim support

For each cited sentence (paragraph sentence, list item or table row), ragpack compares its content words with the redacted cited lines and the cited path's name parts. Words are split on camelCase and snake_case, lowercased and stemmed as in search; words under three characters and stop words are ignored; prefixes of four or more characters match (`config` and `configuration`). A sentence with at least two content words that shares none with its ranged citations gets a `support_warnings` entry:

```text
"Database migrations run nightly on the cluster." shares no terms with [Makefile:1-2]
```

Support warnings never block a write and never quote cited content. Whole-file citations are not checked. Treat a warning as a prompt to re-read the cited lines and fix the citation or the sentence.
