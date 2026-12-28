# Concepts, conventions and the order of writing

## Concepts

The document `concepts` holds the core abstractions of the repository: 5 to 12 of them, or fewer when it has less than 20 source files. For each it names the purpose and the files, then how they relate, a diagram and an order to read them in.

A model answers with JSON, also when it is an agent that calls `write_doc` over MCP:

```json
{"concepts": [{"name": "Scanner", "purpose": "Reads the repository once.", "files": ["src/scan.py:10-80"]}],
 "relations": [{"from": "Scanner", "to": "Pack", "verb": "fills"}],
 "reading_order": ["Scanner", "Pack"]}
```

ragpack checks it and makes the Markdown and the Mermaid diagram itself. Every file must be a scanned file with valid lines, and relations and the reading order may only name known concepts. What is wrong goes back to the model once; if it is still wrong, the document stays as it was and the run goes on.

| Relation | Means | In the diagram |
|---|---|---|
| from code | an import or an SQL reference links files of the two concepts, in either direction; the file that holds it is cited | solid arrow |
| *(inferred)* | no such link was found, or its target was a guess between equal names | dashed arrow |

## Conventions

The document `conventions` lists the commands to build, test and lint, the rules the code follows and what to avoid, with sources. It is also part of the repository skill ([write-back.md](write-back.md#a-skill-of-its-own)).

## Order of writing

1. `concepts`
2. `modules/<name>`, up to three at once with an agent
3. all others, up to three at once with an agent

A step starts when the one before has ended. `overview` and `architecture` get the start of every module document that is written and up to date: at most 2,000 characters each and 20,000 together.

## Two models

A light model can write the module documents while the main model writes the rest. Both use the same agent or provider, account and effort. Without a light model one model writes everything. `ragpack scan` and `ragpack generate` take `--light-model NAME` for one run, `ragpack agents set <id> --light NAME` saves it, and the app has a field for it. The `writer` of each document names its model.

## Related documents

Under every document, the app and the MCP tool `get_doc` list up to 8 written documents that belong to it, with the reason: their modules import each other, or they cite files of the same concept. It is computed when it is asked for and never stored.
