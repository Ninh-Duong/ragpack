import json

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
    stages = [json.loads(line)["stage"] for line in lines[:-1]]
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
