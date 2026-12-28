# Steering with ragpack.toml

Commit a `ragpack.toml` at the root of the scanned repository to tell ragpack what matters. It is read at every scan with Python's `tomllib`; nothing else is needed.

```toml
focus = "The payment flow and its failure handling"
instructions = "Name retry limits and timeouts with their sources."
language = "en"

[[pages]]
id = "data-model"
title = "Data model"
brief = "Tables, their relations and migrations."
```

| Key | Type | Effect |
|---|---|---|
| `focus` | string (≤ 2,000 characters) | added to every document brief and to `AGENTS.md` |
| `instructions` | string (≤ 2,000 characters) | added to every document brief and to `AGENTS.md` |
| `language` | language tag (`en`, `vi`, `pt-BR`) | recorded in the manifest and document chunks; briefs ask writers to use it (default `en`) |
| `[[pages]]` | tables with `id`, `title`, `brief` (≤ 10) | each becomes a pending document `pages/<id>` with that brief |

- Briefs reach agents in the `scan` result (`pending[].brief`) and the own model through `ragpack generate`, so both write with the same steering.
- Problems never stop a scan: unknown keys, wrong types, a bad language tag, missing page fields, duplicate page ids, over-long text, more than 10 pages and invalid TOML are listed in `steering_warnings` (scan result) and the valid keys are used.
- Steering text is secret-redacted and path-scrubbed, then stored in the pack as `steering.json`. Without a `ragpack.toml` that sets something or gives a warning, the pack has no such file.
- ragpack's own fixed documents (`tree`, `security`) stay in English.
