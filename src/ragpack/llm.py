"""Write pending documents with Claude Code or an own model, and self-evaluate with an own model.

Claude goes through the official SDK (`pip install ragpack[claude]`); Ollama through its local HTTP API.
Everything sent to a model is read with read_file, so it is already secret-redacted.
"""

import json
import math
import re
import urllib.request
from collections import deque
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from pathlib import Path

from ragpack import evaluate, writers
from ragpack.pack import (
    MAX_READ_LINES,
    line_counts,
    load_json,
    load_manifest,
    read_file,
    repo_root,
    run_lock,
    steered_brief,
    write_doc,
)

DEFAULT_MODELS = {"claude": "claude-opus-5-6", "ollama": "llama3.1"}
CONTEXT_CHARS = 60_000
FILE_CHARS = 8_000
CLAUDE_CODE = "claude-code"
AGENT_CONTEXT_CHARS = 400_000  # Claude Code takes large prompts; big modules are poorly served by 60,000
AGENT_FILE_CHARS = 40_000
AGENT_WORKERS = 3
MAX_NAMED_FILES = 100

WRITE_PROMPT = """You are documenting a software repository for AI agents that will work on it.
Write the "{doc_id}" document. Brief: {brief}

Rules:
- Markdown. Use "## " section headings. Do not repeat the title.
- After every factual sentence or list item, cite its source as [path:start-end] using the line
  numbers shown below, or [path] for a whole file. Only cite files shown below.
- If something cannot be supported by the files, say so briefly instead of guessing.
- If files are listed as left out or shown in part, say briefly what the document does not cover.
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
        model=model, max_tokens=64000,  # thinking counts towards it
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


def _without_content(doc_id: str, cmap: dict) -> list[str]:
    """Generated and data files a prompt only names: those of the module, or of the repository for other documents."""
    from ragpack.codemap import NO_CONTENT, module_of
    from ragpack.pack import module_doc_id
    return [f["path"] for f in cmap["files"] if f["role"] in NO_CONTENT
            and (not doc_id.startswith("modules/") or module_doc_id(module_of(f["path"])) == doc_id)]


def _relevant_files(doc_id: str, cmap: dict) -> list[str]:
    """Context files for a document: README and entry points first, then by import PageRank (repo map), then path.

    Generated and data files are never among them, see _without_content.
    Packs without an import graph rank every file the same, so the order falls back to path order."""
    from ragpack.codemap import NO_CONTENT, module_of
    from ragpack.graph import ranked
    order = {p: i for i, p in enumerate(ranked(cmap))}
    files = [f for f in cmap["files"] if f["role"] not in NO_CONTENT]
    if doc_id.startswith("modules/"):
        from ragpack.pack import module_doc_id
        picked = [f for f in files if module_doc_id(module_of(f["path"])) == doc_id]
        return [f["path"] for f in sorted(picked, key=lambda f: order.get(f["path"], 0))]
    want = {"overview": ("docs", "entry"), "architecture": ("entry", "source"),
            "usage": ("entry", "docs", "source"), "ops": ("config", "build", "docs")}.get(doc_id, ("entry", "docs", "source"))
    picked = [f for f in files if ("entry" in want and f["entry_point"]) or f["role"] in want]
    picked.sort(key=lambda f: (not f["path"].lower().startswith("readme"), not f["entry_point"],
                               order.get(f["path"], 0)))
    return [f["path"] for f in picked]


def _read(pack: Path, path: str, limit: int) -> str:
    """The first `limit` characters of a file; read_file returns at most MAX_READ_LINES lines a call."""
    text = page = read_file(pack, path)
    while len(text) < limit and page.count("\n") + 1 == MAX_READ_LINES:
        page = read_file(pack, path, text.count("\n") + 2)
        text += f"\n{page}" if page else ""
    return text[:limit]


def _named(label: str, names: list[str]) -> str:
    more = f" and {len(names) - MAX_NAMED_FILES} more" if len(names) > MAX_NAMED_FILES else ""
    return f"\n\n{label}: {', '.join(names[:MAX_NAMED_FILES])}{more}." if names else ""


def _context(pack: Path, paths: list[str], total: int = CONTEXT_CHARS, per_file: int = FILE_CHARS) -> str:
    """Redacted text of the files that fit, in order, then the names of the files that were cut or left out."""
    root, counts = repo_root(pack), line_counts(pack)
    parts, cut, left_out, room = [], [], [], total
    for path in paths:
        # The size on disk rules out most files that do not fit without reading and redacting them.
        text = _read(pack, path, per_file) if min((root / path).stat().st_size, per_file) <= room else None
        if text is None or len(text) > room:
            left_out.append(path)
            continue
        parts.append(f"### {path}\n{text}")
        room -= len(text)
        shown = text.count("\n") + 1
        if len(text) == per_file or shown < counts.get(path, 0):
            cut.append(f"{path} (up to line {shown} of {counts.get(path, shown)})")
    return ("\n\n".join(parts) + _named("Files shown only in part", cut)
            + _named("Files left out for lack of space (do not cite them)", left_out))


# ---------- write run ----------

def _answer(prompt: str, provider: str, model: str | None, kw: dict) -> tuple[str, dict]:
    """(document text, writer entry for the manifest)."""
    if provider == CLAUDE_CODE:
        text, used = writers.claude_code(prompt)
        writer = {"kind": "agent", "name": CLAUDE_CODE, **({"model": used} if used else {})}
    else:
        text = complete(prompt, provider, model, **kw)
        writer = {"kind": "own-model", "provider": provider, "model": model or DEFAULT_MODELS[provider]}
    if not text.strip():
        raise RuntimeError("the model returned an empty answer")
    return text, writer


def _write_one(pack: Path, cmap: dict, doc_id: str, provider: str, model: str | None, kw: dict) -> dict:
    """Write one document; retry once with the citation errors. The status is what write_doc reports."""
    modules = ", ".join(f"{m['name']} ({m['files']} files)" for m in cmap["modules"])
    sizes = (AGENT_CONTEXT_CHARS, AGENT_FILE_CHARS) if provider == CLAUDE_CODE else (CONTEXT_CHARS, FILE_CHARS)
    files = (_context(pack, _relevant_files(doc_id, cmap), *sizes)
             + _named("Generated and data files, content not included (do not cite them)", _without_content(doc_id, cmap)))
    prompt = WRITE_PROMPT.format(doc_id=doc_id, brief=steered_brief(doc_id, cmap, pack), modules=modules, files=files)
    title = doc_id.split("/")[-1].replace("-", " ").capitalize()
    result = write_doc(pack, doc_id, title, *_answer(prompt, provider, model, kw))
    if not result["ok"]:
        fix = f"{prompt}\n\nYour previous answer had invalid citations: {result['citation_errors']}. Rewrite it."
        result = write_doc(pack, doc_id, title, *_answer(fix, provider, model, kw))
    if result["ok"]:
        return {**result, "status": "written"}
    count = len(result["citation_errors"])  # the errors quote the answer, so the message only counts them
    return {**result, "status": "failed", "error": f"{count} invalid citations or diagrams after a second try"}


def reason(e: Exception) -> str:
    """Error text that is safe to show: no local path, and only the type of an error we did not expect."""
    if isinstance(e, OSError) and e.filename and e.strerror:
        return e.strerror
    known = isinstance(e, (RuntimeError, OSError)) or type(e) is ValueError or type(e).__module__.startswith("anthropic")
    return (str(e) if known else "") or type(e).__name__


def _not_written(status: str, error: str) -> dict:
    return {"ok": False, "citation_errors": [], "inferred_items": 0, "status": status, "error": error}


def _outcome(future: Future) -> tuple[dict, str | None]:
    """(result of one document, reason to stop the run or None)."""
    try:
        return future.result(), None
    except writers.WriterStopped as e:
        return _not_written("skipped", str(e)), str(e)
    except (RuntimeError, OSError) as e:  # time limit, refusal, token limit, model unreachable: go on
        return _not_written("failed", reason(e)), None
    except Exception as e:  # noqa: BLE001 - e.g. a rejected API key: every other document would fail too
        return _not_written("failed", reason(e)), reason(e)


class _Run:
    """Results and events of one write run. Only the calling thread uses it, so events never interleave."""

    def __init__(self, doc_ids: list[str], on_event=None):
        self.ids, self.on_event, self.results = doc_ids, on_event or (lambda event: None), {}

    def event(self, doc_id: str, status: str, error: str | None = None) -> None:
        self.on_event({"event": "document", "doc_id": doc_id, "status": status, "done": len(self.results),
                       "total": len(self.ids), **({"error": error} if error else {})})

    def finish(self, doc_id: str, result: dict) -> None:
        self.results[doc_id] = {"doc_id": doc_id, **result}
        self.event(doc_id, result["status"], result.get("error"))

    def close(self, stopped: str | None) -> list[dict]:
        """Skip what was not started; results in document order."""
        for doc_id in self.ids:
            if doc_id not in self.results:
                self.finish(doc_id, _not_written("skipped", stopped or "not started"))
        return [self.results[doc_id] for doc_id in self.ids]

    def write_all(self, write, workers: int) -> list[dict]:
        """Call write(doc_id) for each document, `workers` at a time, until one of them stops the run."""
        queue, active, stopped = deque(self.ids), {}, None
        pool = ThreadPoolExecutor(workers)
        try:
            while active or (queue and not stopped):
                while queue and not stopped and len(active) < workers:
                    doc_id = queue.popleft()
                    self.event(doc_id, "running")
                    active[pool.submit(write, doc_id)] = doc_id
                for future in wait(active, timeout=1, return_when=FIRST_COMPLETED).done:  # timeout: Ctrl+C works
                    result, stop = _outcome(future)
                    stopped = stopped or stop
                    self.finish(active.pop(future), result)
        finally:
            pool.shutdown(wait=False, cancel_futures=True)
        return self.close(stopped)


def skip_all(doc_ids: list[str], why: str, on_event=None) -> list[dict]:
    """Report every document as skipped, for a run that cannot start."""
    return _Run(doc_ids, on_event).close(why)


def generate(pack: Path, provider: str, model: str | None = None, on_event=None, **kw) -> list[dict]:
    """Write every pending or stale document with Claude Code ("claude-code") or an own model; one run per pack.

    on_event gets one dict per document change, always from the calling thread. Errors stay per document."""
    if provider != CLAUDE_CODE and provider not in DEFAULT_MODELS:
        raise ValueError(f"unknown provider {provider!r}")
    with run_lock(pack):
        cmap = load_json(pack, "codemap.json")
        todo = [d["id"] for d in load_manifest(pack)["documents"] if d["status"] in ("pending", "stale")]
        return _Run(todo, on_event).write_all(lambda doc_id: _write_one(pack, cmap, doc_id, provider, model, kw),
                                              AGENT_WORKERS if provider == CLAUDE_CODE else 1)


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
