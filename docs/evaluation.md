# Self-evaluation

ragpack measures how well a pack answers questions about its repository.

1. A model writes questions from the **source code** (not from the pack), each with a reference answer and evidence citations.
2. `eval_check` retrieves the top 5 chunks per question; `citation_match` is true when a retrieved chunk cites one of the evidence files.
3. A model judges whether the retrieved text supports the reference answer; `eval_record` stores the verdicts.
4. Score = questions with a citation match **and** a `supported` verdict, divided by all questions. The report is `eval/report.json`.

With an agent: call `eval_check(pack, items)`, read each item's retrieved `context`, then `eval_record(pack, verdicts)`.
With your own model: `ragpack eval <pack> --provider claude --questions 20`.

The 80% target (spec SC-004) is a baseline to confirm after the first measurements on sample repositories.
