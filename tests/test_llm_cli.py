import json

from test_write_run import CONCEPTS

from ragpack import cli, llm
from ragpack import pack as pk
from ragpack.paths import pack_dir_for


def test_generate_writes_docs_with_retry(sample_repo, monkeypatch):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    calls = []

    def fake_complete(prompt, provider, model=None, **kw):
        calls.append(prompt)
        assert "AKIA" not in prompt  # secrets redacted before reaching a model
        if 'Write the "concepts"' in prompt and "invalid citations" in prompt:
            return CONCEPTS
        if "invalid citations" in prompt or len(calls) > 1:
            return "## About\n\nIt runs with make [Makefile:4-5]."
        return "Wrong [Makefile:1-999]."

    monkeypatch.setattr(llm, "complete", fake_complete)
    results = llm.generate(pack, "ollama")
    assert results and all(r["ok"] for r in results)
    man = pk.load_manifest(pack)
    assert man["writer"]["kind"] == "own-model" and man["writer"]["provider"] == "ollama"
    assert all(d["status"] == "written" for d in man["documents"])


def test_cli_scan_json_and_errors(sample_repo, tmp_path, capsys):
    assert cli.main(["scan", str(sample_repo), "--profile", "quick", "--json", "--progress"]) == 0
    lines = capsys.readouterr().out.strip().splitlines()
    stages = [x["stage"] for x in map(json.loads, lines[:-1]) if "event" not in x]
    assert stages == ["list", "security", "redact", "codemap", "index", "done"]
    assert cli.main(["scan", str(tmp_path), "--json"]) == 1
    assert "error" in json.loads(capsys.readouterr().out)
    assert cli.main(["query", str(tmp_path / "none"), "x"]) == 1


def test_cli_query_and_profiles(sample_repo, capsys, python_parser):
    cli.main(["scan", str(sample_repo), "--profile", "quick"])
    capsys.readouterr()
    assert cli.main(["query", str(sample_repo), "Converter", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)[0]["chunk_id"] == "file:src/app/main.py"
    assert cli.main(["profiles", "--json"]) == 0
    assert "quick" in json.loads(capsys.readouterr().out)


class _Block:
    type = "text"

    def __init__(self, text):
        self.text = text


class _Message:
    def __init__(self, stop_reason, text):
        self.stop_reason = stop_reason
        self.content = [_Block(text)]


class _Stream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


def _fake_anthropic(monkeypatch, reply):
    """Install a fake `anthropic` module; reply(kwargs) -> (stop_reason, text)."""
    import sys
    import types

    calls = []

    class Messages:
        def stream(self, **kwargs):
            calls.append(kwargs)
            return _Stream(_Message(*reply(kwargs)))

        def create(self, **kwargs):
            raise AssertionError("non-streaming create must not be used")

    class Client:
        def __init__(self, api_key=None):
            self.beta = types.SimpleNamespace(messages=Messages())

    monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=Client))
    return calls


def test_claude_streams_with_same_parameters(monkeypatch):
    calls = _fake_anthropic(monkeypatch, lambda kw: ("end_turn", "hello"))
    assert llm._claude("the prompt", llm.DEFAULT_MODELS["claude"], "test-key") == "hello"
    kw = calls[0]
    assert kw["model"] == "claude-opus-5-6" and kw["max_tokens"] == 64000
    assert kw["betas"] == ["server-side-fallback-2026-07-01"] and kw["fallbacks"] == "default"
    assert kw["output_config"] == {"effort": "high"}
    assert kw["messages"] == [{"role": "user", "content": "the prompt"}]


def test_claude_stop_reasons_raise(monkeypatch):
    import pytest

    _fake_anthropic(monkeypatch, lambda kw: ("max_tokens", "cut off"))
    with pytest.raises(RuntimeError, match="output token limit"):
        llm._claude("p", "m", "test-key")
    _fake_anthropic(monkeypatch, lambda kw: ("refusal", ""))
    with pytest.raises(RuntimeError, match="declined"):
        llm._claude("p", "m", "test-key")


def _generate_with_stop(sample_repo, monkeypatch, stop_reason):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)

    def reply(kw):
        if 'Write the "overview" document' in kw["messages"][0]["content"]:
            return stop_reason, "partial"
        if 'Write the "concepts"' in kw["messages"][0]["content"]:
            return "end_turn", CONCEPTS
        return "end_turn", "## About\n\nIt runs with make [Makefile:4-5]."

    calls = _fake_anthropic(monkeypatch, reply)
    results = llm.generate(pack, "claude", api_key="test-key")
    return pack, calls, {r["doc_id"]: r for r in results}


def test_generate_max_tokens_saves_nothing_and_continues(sample_repo, monkeypatch):
    pack, calls, results = _generate_with_stop(sample_repo, monkeypatch, "max_tokens")
    bad = results["overview"]
    assert bad["ok"] is False and "output token limit" in bad["error"]
    assert bad["citation_errors"] == [] and bad["inferred_items"] == 0
    overview_calls = [c for c in calls if 'Write the "overview"' in c["messages"][0]["content"]]
    assert len(overview_calls) == 1  # no retry on max_tokens
    docs = {d["id"]: d["status"] for d in pk.load_manifest(pack)["documents"]}
    assert docs["overview"] == "pending"
    others = [r for k, r in results.items() if k != "overview"]
    assert others and all(r["ok"] for r in others)
    assert all(s == "written" for k, s in docs.items() if k != "overview")


def test_generate_refusal_reported_per_document(sample_repo, monkeypatch):
    pack, _, results = _generate_with_stop(sample_repo, monkeypatch, "refusal")
    assert results["overview"]["ok"] is False and "declined" in results["overview"]["error"]
    assert {d["id"]: d["status"] for d in pk.load_manifest(pack)["documents"]}["overview"] == "pending"


def _ollama_num_ctx(monkeypatch, prompt):
    import io

    seen = {}

    def fake_urlopen(req, timeout=None):
        seen["body"] = json.loads(req.data)
        return io.BytesIO(json.dumps({"message": {"content": "ok"}}).encode())

    monkeypatch.setattr(llm.urllib.request, "urlopen", fake_urlopen)
    assert llm.complete(prompt, "ollama") == "ok"
    return seen["body"]["options"]["num_ctx"]


def test_ollama_context_sized_to_prompt(monkeypatch):
    assert _ollama_num_ctx(monkeypatch, "short") == 8192
    assert _ollama_num_ctx(monkeypatch, "x" * 30_000) == 14336
    assert _ollama_num_ctx(monkeypatch, "x" * 1_000_000) == 32768


def test_evaluate_with_model_bad_json(sample_repo, monkeypatch):
    import pytest

    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    for reply in ("no array here", "[not valid json}]"):
        monkeypatch.setattr(llm, "complete", lambda *a, r=reply, **k: r)
        with pytest.raises(ValueError, match="not a JSON array of questions"):
            llm.evaluate_with_model(pack, "ollama", n=2)


def _own_model(monkeypatch, fail: Exception | None = None):
    from ragpack import settings
    settings.set_value("provider", "ollama")
    settings.set_value("model", "qwen3")
    settings.set_value("ollama_url", "http://127.0.0.1:9")
    calls = []

    def fake_complete(prompt, provider, model=None, **kw):
        calls.append((provider, model, kw.get("ollama_url")))
        if fail:
            raise fail
        return CONCEPTS if 'Write the "concepts"' in prompt else "## About\n\nIt runs with make [Makefile:4-5]."

    monkeypatch.setattr(llm, "complete", fake_complete)
    return calls


def test_scan_writes_docs_with_configured_model(sample_repo, monkeypatch, capsys):
    calls = _own_model(monkeypatch)
    assert cli.main(["scan", str(sample_repo), "--profile", "quick", "--json", "--progress"]) == 0
    lines = [json.loads(line) for line in capsys.readouterr().out.strip().splitlines()]
    assert [x["stage"] for x in lines[:-1] if "event" not in x][-2:] == ["done", "write docs"]
    summary = lines[-1]
    assert summary["documents"] and all(r["ok"] for r in summary["documents"])
    assert [p["doc_id"] for p in summary["pending"]] == ["modules/tests"]  # not selected by default
    assert set(calls) == {("ollama", "qwen3", "http://127.0.0.1:9")}
    man = pk.load_manifest(pack_dir_for(sample_repo))
    assert man["writer"]["provider"] == "ollama"


def test_scan_model_errors_do_not_fail_the_scan(sample_repo, monkeypatch, capsys):
    import urllib.error
    _own_model(monkeypatch, urllib.error.URLError("connection refused"))
    assert cli.main(["scan", str(sample_repo), "--profile", "quick", "--json"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["documents"] and not any(r["ok"] for r in summary["documents"])
    assert all("connection refused" in r["error"] for r in summary["documents"])
    assert summary["pending"]  # deterministic parts written, documents still pending


def test_scan_no_generate_skips_the_model(sample_repo, monkeypatch, capsys):
    calls = _own_model(monkeypatch)
    assert cli.main(["scan", str(sample_repo), "--profile", "quick", "--json", "--no-generate"]) == 0
    assert calls == [] and "documents" not in json.loads(capsys.readouterr().out)


def test_generate_and_eval_default_to_settings(sample_repo, monkeypatch, capsys):
    pk.scan(sample_repo, "quick")
    calls = _own_model(monkeypatch)
    assert cli.main(["generate", str(pack_dir_for(sample_repo)), "--json"]) == 0
    assert set(calls) == {("ollama", "qwen3", "http://127.0.0.1:9")}
    calls.clear()
    seen = {}
    monkeypatch.setattr(llm, "evaluate_with_model",
                        lambda pack, provider, n, model, **kw: seen.update(p=provider, m=model, **kw)
                        or {"score": 1, "supported": 1, "total": 1})
    assert cli.main(["eval", str(pack_dir_for(sample_repo)), "--provider", "claude", "--model", "x"]) == 0
    assert seen == {"p": "claude", "m": "x", "ollama_url": "http://127.0.0.1:9"}
