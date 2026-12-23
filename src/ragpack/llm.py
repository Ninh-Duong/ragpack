"""Optional own model: write pending documents and run self-evaluation without an agent.

Claude goes through the official SDK (`pip install ragpack[claude]`); Ollama through its local HTTP API.
Everything sent to a model is read with read_file, so it is already secret-redacted.
"""

import json
import math
import re
import urllib.request
from pathlib import Path

from ragpack import evaluate
from ragpack.pack import load_json, load_manifest, read_file, steered_brief, write_doc

DEFAULT_MODELS = {"claude": "claude-opus-5-5", "ollama": "llama3.1"}
CONTEXT_CHARS = 60_000
FILE_CHARS = 8_000

WRITE_PROMPT = """You are documenting a software repository for AI agents that will work on it.
Write the "{doc_id}" document. Brief: {brief}

Rules:
- Markdown. Use "## " section headings. Do not repeat the title.
- After every factual sentence or list item, cite its source as [path:start-end] using the line
  numbers shown below, or [path] for a whole file. Only cite files shown below.
- If something cannot be supported by the files, say so briefly instead of guessing.
- Output only the document body.

Code map (modules): {modules}

Files (line-numbered, secrets redacted):
{files}"""


def complete(prompt: str, provider: str, model: str | None = None, api_key: str | None = None,
             ollama_url: str = "http://localhost:11434") -> str:
    model = model or DEFAULT_MODELS[provider]
    if provider == "claude":
        return _claude(prompt, model, api_key)
    if provider == "ollama":
        body = json.dumps({"model": model, "stream": False,
                           "messages": [{"role": "user", "content": prompt}],
                           "options": {"num_ctx": ollama_context(prompt)}}).encode()
        req = urllib.request.Request(f"{ollama_url}/api/chat", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=600) as r:
            return json.loads(r.read())["message"]["content"]
    raise ValueError(f"unknown provider {provider!r}")


def ollama_context(prompt: str) -> int:
    """Context window for Ollama: ~3 chars per token plus 4,096 for the answer, in [8192, 32768]."""
    return min(32768, max(8192, math.ceil((len(prompt) / 3 + 4096) / 1024) * 1024))


def _claude(prompt: str, model: str, api_key: str | None) -> str:
    try:
        import anthropic
    except ImportError:
        raise RuntimeError("Claude support is not installed; run: uv sync --extra claude")
    if not api_key:
        from ragpack.settings import api_key as stored_key
        api_key = stored_key()  # key saved by the desktop app; else the SDK's own resolution
    client = anthropic.Anthropic(api_key=api_key) if api_key else anthropic.Anthropic()
    with client.beta.messages.stream(
        model=model, max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        output_config={"effort": "high"},
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        response = stream.get_final_message()
    if response.stop_reason == "refusal":
        raise RuntimeError("the model declined this request")
    if response.stop_reason == "max_tokens":
        raise RuntimeError("the model stopped at the output token limit; the answer would be incomplete")
    return "".join(b.text for b in response.content if b.type == "text")


def _relevant_files(doc_id: str, cmap: dict) -> list[str]:
    """Context files for a document: README and entry points first, then by import PageRank (repo map), then path.

    Packs without an import graph rank every file the same, so the order falls back to path order."""
    from ragpack.graph import ranked
    order = {p: i for i, p in enumerate(ranked(cmap))}
    files = cmap["files"]
    if doc_id.startswith("modules/"):
        from ragpack.codemap import module_of
        from ragpack.pack import module_doc_id
        picked = [f for f in files if module_doc_id(module_of(f["path"])) == doc_id]
        return [f["path"] for f in sorted(picked, key=lambda f: order.get(f["path"], 0))]
    want = {"overview": ("docs", "entry"), "architecture": ("entry", "source"),
            "usage": ("entry", "docs", "source"), "ops": ("config", "build", "docs")}.get(doc_id, ("entry", "docs", "source"))
    picked = [f for f in files if ("entry" in want and f["entry_point"]) or f["role"] in want]
    picked.sort(key=lambda f: (not f["path"].lower().startswith("readme"), not f["entry_point"],
                               order.get(f["path"], 0)))
    return [f["path"] for f in picked]


def _context(pack: Path, paths: list[str]) -> str:
    parts, used = [], 0
    for path in paths:
        text = read_file(pack, path)[:FILE_CHARS]
        if used + len(text) > CONTEXT_CHARS:
            break
        parts.append(f"### {path}\n{text}")
        used += len(text)
    return "\n\n".join(parts)


def generate(pack: Path, provider: str, model: str | None = None, **kw) -> list[dict]:
    """Write every pending or stale document; retry once with the citation errors."""
    cmap = load_json(pack, "codemap.json")
    modules = ", ".join(f"{m['name']} ({m['files']} files)" for m in cmap["modules"])
    writer = {"kind": "own-model", "provider": provider, "model": model or DEFAULT_MODELS[provider]}
    results = []
    for d in [d for d in load_manifest(pack)["documents"] if d["status"] in ("pending", "stale")]:
        prompt = WRITE_PROMPT.format(doc_id=d["id"], brief=steered_brief(d["id"], cmap, pack), modules=modules,
                                     files=_context(pack, _relevant_files(d["id"], cmap)))
        title = d["id"].split("/")[-1].replace("-", " ").capitalize()
        try:
            result = write_doc(pack, d["id"], title, complete(prompt, provider, model, **kw), writer)
            if not result["ok"]:
                fix = f"{prompt}\n\nYour previous answer had invalid citations: {result['citation_errors']}. Rewrite it."
                result = write_doc(pack, d["id"], title, complete(fix, provider, model, **kw), writer)
        except (RuntimeError, OSError) as e:  # refusal, token limit, missing SDK, model unreachable: go on
            result = {"ok": False, "citation_errors": [], "inferred_items": 0, "error": str(e)}
        results.append({"doc_id": d["id"], **result})
    return results


QUESTION_PROMPT = """Write {n} questions a developer new to this repository would ask, each answerable
from the files below. Reply with only a JSON array of objects with keys "question", "answer" and
"evidence" (a list of "path:start-end" citations).

{files}"""

JUDGE_PROMPT = """Question: {question}
Reference answer: {answer}
Retrieved context:
{context}

Does the retrieved context support the reference answer? Reply with one word: supported or unsupported."""


def _questions(reply: str) -> list:
    match = re.search(r"\[.*\]", reply, re.S)
    try:
        items = json.loads(match.group(0)) if match else None
    except json.JSONDecodeError:
        items = None
    if not isinstance(items, list):
        raise ValueError("model reply was not a JSON array of questions")
    return items


def evaluate_with_model(pack: Path, provider: str, n: int = 20, model: str | None = None, **kw) -> dict:
    cmap = load_json(pack, "codemap.json")
    paths = [f["path"] for f in cmap["files"] if f["role"] in ("source", "config", "docs")]
    reply = complete(QUESTION_PROMPT.format(n=n, files=_context(pack, paths)), provider, model, **kw)
    items = _questions(reply)[:n]
    checked = evaluate.eval_check(pack, items)
    verdicts = []
    for i, it in enumerate(checked):
        answer = complete(JUDGE_PROMPT.format(question=it["question"], answer=it["answer"],
                                              context="\n---\n".join(it["context"])), provider, model, **kw)
        verdicts.append({"index": i, "judge": "unsupported" if "unsupported" in answer.lower() else "supported"})
    return evaluate.eval_record(pack, verdicts)
