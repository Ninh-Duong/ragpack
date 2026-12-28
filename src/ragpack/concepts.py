"""Core concepts of a repository: a model names them as JSON, ragpack checks them and draws the diagram.

Also the related documents of a document, computed from the import graph and the concepts when it is read.
"""

import json
import re
from collections import defaultdict
from pathlib import Path

from ragpack import graph
from ragpack.codemap import module_names, module_of
from ragpack.freshness import parse
from ragpack.pack import CITATION, SCAN_DOCS, doc_path, load_json, load_manifest, module_doc_id, read_document
from ragpack.redact import clean

LEAST, MOST = 5, 12
SMALL_REPOSITORY = 20  # with fewer source files, fewer than LEAST concepts are fine
MAX_EVIDENCE = 3
MAX_RELATED = 8
RELATIONS, ORDER = "How they relate", "Reading order"
BRIEF = """The {least} to {most} core abstractions a newcomer has to understand, how they relate, and in which order to \
read them. The document body is one JSON object and nothing else; ragpack makes the Markdown and the diagram from it: \
{{"concepts": [{{"name": "short name", "purpose": "what it is for, in one to three sentences", \
"files": ["path:start-end"]}}], \
"relations": [{{"from": "name", "to": "name", "verb": "short verb"}}], "reading_order": ["name"]}}. \
Use exactly these keys. Every concept has at least one file, with the lines that define it. Relations and the reading \
order use the names of the concepts."""


def _least(cmap: dict) -> int:
    return LEAST if sum(f["role"] == "source" for f in cmap["files"]) >= SMALL_REPOSITORY else 1


def brief(cmap: dict) -> str:
    return BRIEF.format(least=_least(cmap), most=MOST)


# ---------- parse and check ----------

def _label(value) -> str:
    """One redacted line without the characters that end a Mermaid label or start a citation; "" when it says nothing."""
    text = " ".join(re.sub(r'["`<>;|\[\]{}\\]', " ", clean(value)).split()) if isinstance(value, str) else ""
    return text if re.search(r"\w", text) else ""


def _list(data: dict, key: str, kind: type) -> list:
    value = data.get(key)
    if not isinstance(value, list) or not all(isinstance(item, kind) for item in value):
        raise ValueError(f'"{key}" must be a list of {"objects" if kind is dict else "strings"}')
    return value


def _parse(reply: str) -> dict:
    match = re.search(r"\{.*\}", reply, re.S)
    try:
        return json.loads(match.group(0)) if match else {}
    except (ValueError, RecursionError):
        raise ValueError("the answer is not one valid JSON object") from None


def _file(ref: str, lines: dict[str, int], problems: list[str]) -> dict:
    path, start, end = parse(ref.strip())
    if path not in lines:
        problems.append(f"{ref}: file not in the scanned repository")
    elif start is not None and not 1 <= start <= end <= lines[path]:
        problems.append(f"{ref}: lines outside 1-{lines[path]}")
    return {"path": path, "start": start, "end": end}


def _concept(item: dict, lines: dict[str, int], problems: list[str]) -> dict:
    name, purpose = _label(item.get("name")), item.get("purpose")
    files = [_file(ref, lines, problems) for ref in _list(item, "files", str)]
    # Leading Markdown would turn the paragraph into a list, a table or a code fence.
    purpose = re.sub(r"^[^\w(]+", "", " ".join(clean(purpose).split())) if isinstance(purpose, str) else ""
    if not (name and purpose and files):
        problems.append(f'concept "{name}" needs a name, a purpose and at least one file')
    return {"name": name, "purpose": purpose, "files": files}


def _relations(items: list[dict], concepts: list[dict], cmap: dict, problems: list[str]) -> list[dict]:
    """Relations with `certain`: an import or SQL reference that was no guess links files of both concepts."""
    files = {c["name"]: {f["path"] for f in c["files"]} for c in concepts}
    links = {f["path"]: set(f.get("imports", [])) - set(f.get("inferred_imports", [])) for f in cmap["files"]}
    out = []
    for item in items:
        a, b, verb = (_label(item.get(key)) for key in ("from", "to", "verb"))
        if a not in files or b not in files or a == b or not verb:
            problems.append(f'relation "{a}" to "{b}" needs two different known concepts and a verb')
            continue
        evidence = sorted({p for x, y in ((a, b), (b, a)) for p in files[x] if links.get(p, set()) & files[y]})
        out.append({"from": a, "to": b, "verb": verb, "certain": bool(evidence), "evidence": evidence[:MAX_EVIDENCE]})
    return out


def build(reply: str, cmap: dict) -> dict:
    """The concepts of a model's JSON answer, checked against the code map; ValueError names everything that is wrong."""
    data, problems = _parse(reply), []
    lines = {f["path"]: f["lines"] for f in cmap["files"]}
    concepts = [_concept(item, lines, problems) for item in _list(data, "concepts", dict)]
    names = [c["name"] for c in concepts]
    if not _least(cmap) <= len(names) <= MOST:
        problems.append(f"{len(names)} concepts; give {_least(cmap)} to {MOST}")
    if len(set(names)) < len(names):
        problems.append("two concepts have the same name")
    relations = _relations(_list(data, "relations", dict), concepts, cmap, problems)
    order = list(dict.fromkeys(_label(name) for name in _list(data, "reading_order", str)))
    problems += [f'reading order: "{name}" is not a concept' for name in order if name not in names]
    if problems:
        raise ValueError("; ".join(problems))
    return {"concepts": concepts, "relations": relations,
            "reading_order": order + [name for name in names if name not in order]}


# ---------- render ----------

def _cite(file: dict) -> str:
    return f"[{file['path']}:{file['start']}-{file['end']}]" if file["start"] else f"[{file['path']}]"


def _diagram(concepts: dict) -> list[str]:
    ids = {c["name"]: f"c{i}" for i, c in enumerate(concepts["concepts"])}
    return ["```mermaid", "flowchart LR", *(f'  {key}["{name}"]' for name, key in ids.items()),
            *(f'  {ids[r["from"]]} {"-->" if r["certain"] else "-.->"}|"{r["verb"]}"| {ids[r["to"]]}'
              for r in concepts["relations"]), "```"]


def render(concepts: dict) -> str:
    """Markdown of build(): cited concepts, their relations with a diagram, and the reading order.
    A relation without a link in the code cites nothing, so write_doc labels it *(inferred)*."""
    first = {c["name"]: _cite(c["files"][0]) for c in concepts["concepts"]}
    lines = [f"Core abstractions: {', '.join(f'{name} {cite}' for name, cite in first.items())}.", ""]
    for c in concepts["concepts"]:
        lines += [f"## {c['name']}", "", f"{c['purpose']} {' '.join(map(_cite, c['files']))}", ""]
    lines += [f"## {RELATIONS}", "", *_diagram(concepts), ""]
    for r in concepts["relations"]:
        source = f": from code {' '.join(f'[{p}]' for p in r['evidence'])}" if r["certain"] else ""
        lines.append(f"- **{r['from']}** {r['verb']} **{r['to']}**{source}")
    lines += ["", f"## {ORDER}", "", *(f"{i}. {name} {first[name]}" for i, name in enumerate(concepts["reading_order"], 1))]
    return "\n".join(lines)


# ---------- related documents ----------

def _written_concepts(pack: Path) -> dict[str, set[str]]:
    """{concept: its files} from the sections of the written document."""
    path = doc_path(pack, "concepts")
    parts = re.split(r"(?m)^## (.+)$", read_document(path)[1]) if path.is_file() else []
    return {name: {m.group(1) for m in CITATION.finditer(text)}
            for name, text in zip(parts[1::2], parts[2::2], strict=True) if name not in (RELATIONS, ORDER)}


def _module_links(cmap: dict) -> dict[str, dict[str, str]]:
    """{module document: {other module document: how the two import each other}}."""
    uses = {module_doc_id(m["name"]): {module_doc_id(d) for d in m.get("depends_on", [])} for m in cmap["modules"]}
    out = defaultdict(dict)
    for one, targets in uses.items():
        for other in targets:
            both = one in uses.get(other, ())
            out[one][other] = "imports this module and is imported by it" if both else "imported by this module"
            out[other].setdefault(one, "imports this module and is imported by it" if both else "imports this module")
    return out


def related(pack: Path) -> dict[str, list[dict]]:
    """For every written document the written ones linked to it, by imports between modules or by a shared concept,
    closest first."""
    cmap = load_json(pack, "codemap.json", {"modules": [], "files": []})
    docs = {d["id"]: set(d["citations"]) for d in load_manifest(pack)["documents"]
            if d["id"] not in SCAN_DOCS and d["status"] != "pending" and doc_path(pack, d["id"]).is_file()}
    names, modules = module_names(cmap), defaultdict(set)
    for path in graph.edges(cmap):
        modules[module_doc_id(module_of(path, names))].add(path)
    concepts, links = _written_concepts(pack), _module_links(cmap)
    titles = {i: read_document(doc_path(pack, i))[0].get("title", i) for i in docs}
    about = {i: {name for name, files in concepts.items() if files & modules.get(i, cited)} for i, cited in docs.items()}
    out = {}
    for one in docs:
        found = []
        for other in docs:
            shared, link = sorted(about[one] & about[other]), links[one].get(other)
            if other != one and (shared or link):
                why = [*([link] if link else []), *([f"shares {', '.join(shared[:3])}"] if shared else [])]
                found.append((not link, -len(shared), other, "; ".join(why)))
        out[one] = [{"doc_id": other, "title": titles[other], "why": why} for _, _, other, why in sorted(found)[:MAX_RELATED]]
    return out
