# Data model: pack quality benchmark

No pack format change. New files only.

## Case file (`bench/cases/<name>.json`)

```json
{
  "docs": [{"id": "overview", "title": "Overview", "body": "## Purpose\n\n... [README.md:1-3]"}],
  "questions": [{"question": "How do I add an expense?", "evidence": ["tally/cli.py"], "answer": ["add"]}]
}
```

| Field | Type | Notes |
|---|---|---|
| `docs[].id` | string | one of `overview`, `architecture`, `usage`, `ops` |
| `docs[].body` | string | Markdown with `##` sections; every claim cited; must pass `write_doc` |
| `questions[].evidence` | string[] | repository-relative file paths; any one cited in the top hits is a citation match |
| `questions[].answer` | string[] | answer terms; all must occur (case-insensitive) in the top-5 hit text |

## Report

```json
{
  "environment": {"vector_search": true, "embedding_model": "BAAI/bge-small-en-v1.5", "symbols": 40, "questions": 24, "k": 5},
  "repos": {"tally": {"bm25": {"recall@1": 0.5, "recall@3": 0.8, "recall@5": 0.9, "mrr": 0.7,
                               "citation_match": 0.9, "score": 0.8, "questions": 8},
                      "hybrid": {"...": "same keys"},
                      "existence": {"ratio": 1.0, "entities": 12, "missing": []}}},
  "overall": {"bm25": {"...": "macro over all questions"}, "hybrid": {"...": "or {\"skipped\": reason}"},
              "existence": {"ratio": 1.0, "entities": 36, "missing": []}}
}
```
