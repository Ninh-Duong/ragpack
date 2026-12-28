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
from functools import partial
from pathlib import Path

from ragpack import evaluate, writers
from ragpack.codemap import NO_CONTENT, module_names, module_of
from ragpack.pack import (
    MAX_READ_LINES,
    SCAN_DOCS,
    doc_path,
    line_counts,
    load_json,
    load_manifest,
    module_doc_id,
    read_document,
    read_file,
    repo_root,
    run_lock,
    steered_brief,
    without_diagrams,
    write_doc,
    write_stage,
)
from ragpack.progress import Progress

DEFAULT_MODELS = {"claude": "claude-opus-5-6", "ollama": "llama3.1"}
CONTEXT_CHARS = 60_000
FILE_CHARS = 8_000
CLAUDE_CODE = "claude-code"
AGENT_CONTEXT_CHARS = 400_000  # Claude Code takes large prompts; big modules are poorly served by 60,000
AGENT_FILE_CHARS = 40_000
AGENT_WORKERS = 3
MAX_NAMED_FILES = 100
SUMMARIES_CHARS = 20_000  # of all module documents in the prompt of a document that sums them up
SUMMARY_CHARS = 2_000
SIDE_FOLDERS = {"test", "tests", "doc", "docs", "spec", "specs"}  # their modules are not written by default

WRITE_PROMPT = """You are documenting a software repository for AI agents that will work on it.
Write the "{doc_id}" document. Brief: {brief}

Rules:
{rules}
- If something cannot be supported by the files, say so briefly instead of guessing.
- Output only the document body.

Code map (modules): {modules}

Files (line-numbered, secrets redacted):
{files}"""

MARKDOWN_RULES = """- Markdown. Use "## " section headings. Do not repeat the title.
- After every factual sentence or list item, cite its source as [path:start-end] using the line
  numbers shown below, or [path] for a whole file. Only cite files shown below.
- If files are listed as left out or shown in part, say briefly what the document does not cover."""
CONCEPT_RULES = """- Only name files shown below, as path:start-end with the line numbers shown."""

FIX_PROMPT = """These citations or diagrams in your document are not valid:
{errors}

Correct the document.
- Only cite files shown earlier in this conversation, as [path:start-end] with the line numbers shown there,
  or [path] for a whole file.
- Output the whole document body again, and nothing else."""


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
    names = module_names(cmap)
    return [f["path"] for f in cmap["files"] if f["role"] in NO_CONTENT
            and (not doc_id.startswith("modules/") or module_doc_id(module_of(f["path"], names)) == doc_id)]


def _relevant_files(doc_id: str, cmap: dict) -> list[str]:
    """Context files for a document: README and entry points first, then by import PageRank (repo map), then path.

    Generated and data files are never among them, see _without_content.
    Packs without an import graph rank every file the same, so the order falls back to path order."""
    from ragpack.graph import ranked
    order = {p: i for i, p in enumerate(ranked(cmap))}
    files = [f for f in cmap["files"] if f["role"] not in NO_CONTENT]
    if doc_id.startswith("modules/"):
        names = module_names(cmap)
        picked = [f for f in files if module_doc_id(module_of(f["path"], names)) == doc_id]
        return [f["path"] for f in sorted(picked, key=lambda f: order.get(f["path"], 0))]
    want = {"overview": ("docs", "entry"), "architecture": ("entry", "source"),
            "usage": ("entry", "docs", "source"), "ops": ("config", "build", "docs"),
            "concepts": ("entry", "source"), "conventions": ("config", "build", "docs")}.get(doc_id, ("entry", "docs", "source"))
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


def _summaries(pack: Path, doc_id: str) -> str:
    """The start of every written module document, for the documents that sum them up; the more there are, the shorter."""
    if doc_id not in ("overview", "architecture"):
        return ""
    ids = [d["id"] for d in load_manifest(pack)["documents"]
           if d["id"].startswith("modules/") and d["status"] == "written" and doc_path(pack, d["id"]).is_file()]
    parts, room = [], min(SUMMARY_CHARS, SUMMARIES_CHARS // max(len(ids), 1))
    for module in ids:
        text = without_diagrams(read_document(doc_path(pack, module))[1]).strip()
        parts.append(f"{module}:\n{text if len(text) <= room else text[:room].rsplit(maxsplit=1)[0]}")  # no half citation
    return ("\n\nModule documents, already checked; you may also cite the sources they cite:\n\n" + "\n\n".join(parts)
            if parts else "")


# ---------- choice of documents ----------

def _prompt(pack: Path, cmap: dict, doc_id: str, files: str) -> str:
    modules = ", ".join(f"{m['name']} ({m['files']} files)" for m in cmap["modules"])
    files += _named("Generated and data files, content not included (do not cite them)", _without_content(doc_id, cmap))
    files += _summaries(pack, doc_id)
    rules = CONCEPT_RULES if doc_id == "concepts" else MARKDOWN_RULES
    return WRITE_PROMPT.format(doc_id=doc_id, rules=rules, brief=steered_brief(doc_id, cmap, pack), modules=modules, files=files)


def _estimate(pack: Path, cmap: dict, doc_id: str) -> int:
    """Input tokens of the prompt: _context() by size on disk, without reading a file."""
    # ponytail: 4 characters per token and the limits of an agent; an own model gets less code
    root, lines, room = repo_root(pack), {f["path"]: f["lines"] for f in cmap["files"]}, AGENT_CONTEXT_CHARS
    for path in _relevant_files(doc_id, cmap):
        try:
            size = (root / path).stat().st_size
        except OSError:  # deleted since the scan
            continue
        size = min(size + lines[path] * (len(str(lines[path])) + 2), AGENT_FILE_CHARS)  # each line has its number
        room -= size if size <= room else 0
    return (len(_prompt(pack, cmap, doc_id, "")) + AGENT_CONTEXT_CHARS - room) // 4


def _side_modules(cmap: dict) -> set[str]:
    """Documents of modules that hold only tests or docs, or lie in a folder for tests, docs or specs or a hidden one."""
    names, roles = module_names(cmap), {}
    for f in cmap["files"]:
        roles.setdefault(module_of(f["path"], names), set()).add(f["role"])
    return {module_doc_id(name) for name, found in roles.items() if found <= {"test", "docs"}
            or any(part.startswith(".") or part in SIDE_FOLDERS for part in name.lower().split("/"))}


def documents(pack: Path) -> list[dict]:
    """The documents a model writes: status, estimated input tokens, and whether a run writes them by default."""
    cmap = load_json(pack, "codemap.json")
    side = _side_modules(cmap)
    return [{"id": d["id"], "status": d["status"], "tokens": _estimate(pack, cmap, d["id"]),
             "selected": d["status"] == "stale" or (d["status"] == "pending" and d["id"] not in side)}
            for d in load_manifest(pack)["documents"] if d["id"] not in SCAN_DOCS]


def _to_write(pack: Path, docs: list[str] | None) -> list[str]:
    """Document ids in manifest order: the chosen ones, or every pending and stale one."""
    known = [d for d in load_manifest(pack)["documents"] if d["id"] not in SCAN_DOCS]
    if docs is None:
        return [d["id"] for d in known if d["status"] in ("pending", "stale")]
    if unknown := sorted(set(docs) - {d["id"] for d in known}):
        raise ValueError(f"this pack has no document {', '.join(unknown)}")
    return [d["id"] for d in known if d["id"] in docs]


# ---------- write run ----------

def _answer(prompt: str, provider: str, model: str | None, kw: dict) -> tuple[str, dict]:
    """(document text, writer entry for the manifest) of an own model."""
    text = complete(prompt, provider, model, **kw)
    if not text.strip():
        raise RuntimeError("the model returned an empty answer")
    return text, {"kind": "own-model", "provider": provider, "model": model or DEFAULT_MODELS[provider]}


def _resend(prompt: str, errors: list[str]) -> str:
    return f"{prompt}\n\nYour previous answer had invalid citations: {errors}. Rewrite it."


def _by_model(prompt: str, save, step, provider: str, model: str | None, kw: dict) -> dict:
    """Own models have no session, so a correction sends the whole prompt again."""
    def attempt(text: str) -> dict:
        step("sent")
        answer = _answer(text, provider, model, kw)
        step("checking")
        return save(*answer)

    result = attempt(prompt)
    if not result["ok"]:
        step("correcting")
        result = attempt(_resend(prompt, result["citation_errors"]))
    return {**result, "tokens": None}


def _by_agent(prompt: str, save, step, choice: writers.Choice) -> dict:
    """One session: the correction names only the errors. Without the session, a new one gets the whole prompt."""
    def store(answer: writers.Answer, tokens: dict | None) -> dict:
        step("checking")
        writer = {"kind": "agent", "name": CLAUDE_CODE, **({"model": answer.model} if answer.model else {}),
                  **({"tokens": tokens} if tokens else {})}
        return {**save(answer.text, writer), "tokens": tokens}

    with writers.ClaudeCode(choice, step) as agent:
        first = agent.ask(prompt)
        result = store(first, first.tokens)
        if result["ok"]:
            return result
        step("correcting")
        try:
            second = agent.ask(FIX_PROMPT.format(errors="\n".join(f"- {e}" for e in result["citation_errors"])))
            return store(second, second.tokens)
        except writers.SessionLost:
            pass  # leave the block first, so the lost session is ended before a new one starts
    with writers.ClaudeCode(choice, step) as agent:
        second = agent.ask(_resend(prompt, result["citation_errors"]))
    both = first.tokens and second.tokens  # one unknown part makes the sum unknown
    return store(second, {k: first.tokens[k] + second.tokens[k] for k in ("input", "output")} if both else None)


def _write_one(pack: Path, cmap: dict, doc_id: str, provider: str, model: str | None, kw: dict,
               choice: writers.Choice | None = None, progress: Progress | None = None) -> dict:
    """Write one document, with at most one correction. The status is what write_doc reports."""
    step = partial((progress or Progress()).write, doc_id)
    paths = _relevant_files(doc_id, cmap)
    sizes = (AGENT_CONTEXT_CHARS, AGENT_FILE_CHARS) if provider == CLAUDE_CODE else (CONTEXT_CHARS, FILE_CHARS)
    files = _context(pack, paths, *sizes)
    prompt = _prompt(pack, cmap, doc_id, files)
    step("preparing", len(re.findall(r"(?m)^### ", files)), len(paths))  # lines of a file start with their number
    save = partial(write_doc, pack, doc_id, doc_id.split("/")[-1].replace("-", " ").capitalize())
    if provider == CLAUDE_CODE:
        result = _by_agent(prompt, save, step, choice)
    else:
        result = _by_model(prompt, save, step, provider, model, kw)
    if result["ok"]:
        return {**result, "status": "written"}
    count = len(result["citation_errors"])  # the errors quote the answer, so the message only counts them
    error = "no valid list of concepts" if doc_id == "concepts" else f"{count} invalid citations or diagrams"
    return {**result, "status": "failed", "error": f"{error} after a second try"}


def reason(e: Exception) -> str:
    """Error text that is safe to show: no local path, and only the type of an error we did not expect."""
    if isinstance(e, OSError) and e.filename and e.strerror:
        return e.strerror
    known = isinstance(e, (RuntimeError, OSError)) or type(e) is ValueError or type(e).__module__.startswith("anthropic")
    return (str(e) if known else "") or type(e).__name__


def _not_written(status: str, error: str) -> dict:
    return {"ok": False, "citation_errors": [], "inferred_items": 0, "status": status, "error": error,
            "tokens": None}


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

    def __init__(self, doc_ids: list[str], on_event=None, progress: Progress | None = None):
        self.ids, self.on_event, self.results = doc_ids, on_event or (lambda event: None), {}
        self.progress = progress or Progress()
        self.progress.document_count = len(doc_ids)

    def event(self, doc_id: str, status: str, error: str | None = None) -> None:
        self.on_event({"event": "document", "doc_id": doc_id, "status": status, "done": len(self.results),
                       "total": len(self.ids), **({"error": error} if error else {})})

    def finish(self, doc_id: str, result: dict) -> None:
        self.results[doc_id] = {"doc_id": doc_id, **result}
        self.progress.write(doc_id, result["status"])
        self.event(doc_id, result["status"], result.get("error"))

    def close(self, stopped: str | None) -> list[dict]:
        """Skip what was not started; results in document order."""
        for doc_id in self.ids:
            if doc_id not in self.results:
                self.finish(doc_id, _not_written("skipped", stopped or "not started"))
        return [self.results[doc_id] for doc_id in self.ids]

    def write_all(self, write, workers: int) -> list[dict]:
        """Call write(doc_id) for each document, `workers` at a time and one stage after the other, until one of them
        stops the run."""
        queue, active, stopped = deque(sorted(self.ids, key=write_stage)), {}, None
        pool = ThreadPoolExecutor(workers)
        try:
            while active or (queue and not stopped):
                while queue and not stopped and len(active) < workers and all(
                        write_stage(running) == write_stage(queue[0]) for running in active.values()):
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


def skip_all(doc_ids: list[str], why: str, on_event=None, progress: Progress | None = None) -> list[dict]:
    """Report every document as skipped, for a run that cannot start."""
    return _Run(doc_ids, on_event, progress).close(why)


def generate(pack: Path, provider: str, model: str | None = None, on_event=None, docs: list[str] | None = None,
             choice: writers.Choice | None = None, progress: Progress | None = None, light_model: str | None = None,
             **kw) -> list[dict]:
    """Write documents with Claude Code ("claude-code") or an own model; one run per pack. Errors stay per document.

    `docs` are the ids to write, also ones already written; None means every pending or stale document. `choice` is
    the account, model and effort of the agent; None means its saved defaults. on_event gets one dict per document
    change, always from the calling thread; `progress` is told every step from the thread that takes it. `light_model`
    writes the module documents, with the same account and effort; without it `model` or `choice` writes everything."""
    if provider != CLAUDE_CODE and provider not in DEFAULT_MODELS:
        raise ValueError(f"unknown provider {provider!r}")
    if provider == CLAUDE_CODE:
        choice = choice or writers.choice(CLAUDE_CODE)
    main = light = (model, choice)
    if light_model:
        light = (light_model, choice and writers.choice(CLAUDE_CODE, choice.profile, light_model, choice.effort))

    def write(doc_id: str) -> dict:
        used, agent = light if doc_id.startswith("modules/") else main
        return _write_one(pack, cmap, doc_id, provider, used, kw, agent, run.progress)

    with run_lock(pack):
        cmap = load_json(pack, "codemap.json")
        run = _Run(_to_write(pack, docs), on_event, progress)
        return run.write_all(write, AGENT_WORKERS if provider == CLAUDE_CODE else 1)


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
