"""Feature 006: the offline pack quality benchmark."""

import json
import re
from pathlib import Path

import numpy as np
import pytest

from ragpack import bench, index
from ragpack import pack as pk
from ragpack.paths import pack_dir_for
from ragpack.redact import ABS_PATH


def _hit(*paths: str, text: str = "") -> dict:
    return {"citations": list(paths), "text": text}


def test_metrics_on_a_known_ranking():
    hits = [_hit("README.md:1-3", text="Install it"), _hit("a.py"), _hit("b.py:2-4", text="calls helper"),
            _hit("c.py")]
    assert bench.recall_at(hits, ["b.py", "c.py"], 1) == 0
    assert bench.recall_at(hits, ["b.py", "c.py"], 3) == 0.5
    assert bench.recall_at(hits, ["b.py", "c.py"], 5) == 1.0
    assert bench.reciprocal_rank(hits, ["b.py"]) == pytest.approx(1 / 3)
    assert bench.reciprocal_rank(hits, ["missing.py"]) == 0.0
    assert bench.supported(hits, ["INSTALL", "helper"]) and not bench.supported(hits, ["helper"], k=2)
    row = bench.score_question(hits, {"evidence": ["b.py"], "answer": ["helper"]})
    assert row == {"recall@1": 0.0, "recall@3": 1.0, "recall@5": 1.0, "mrr": pytest.approx(1 / 3),
                   "citation_match": 1.0, "score": 1.0}
    assert bench.score_question(hits, {"evidence": ["b.py"], "answer": ["absent"]})["score"] == 0.0
    assert bench.aggregate([row, {**row, "score": 0.0}])["score"] == 0.5


def test_entities_skip_commands_flags_constants_and_fences():
    body = ("Call `Ledger.load()` and `to_csv`, see `src/app/main.py`; run `make run` with `--debug`; "
            "set `PORT`.\n\n```python\n`not_this`\n```")
    assert bench.entities(body) == ["Ledger.load", "to_csv", "src/app/main.py"]


def test_existence_ratio_counts_real_and_invented_names(sample_repo):
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    assert bench.existence_ratio(pack) == {"ratio": None, "entities": 0, "existing": 0, "missing": []}
    body = "## Files\n\n`src/app/main.py` uses `util` and `made_up_helper` [src/app/main.py:1-2]."
    assert pk.write_doc(pack, "overview", "Overview", body)["ok"]
    assert bench.existence_ratio(pack) == {"ratio": 0.667, "entities": 3, "existing": 2, "missing": ["made_up_helper"]}


SAMPLE = {
    "README.md": "# tiny\n\nA tiny greeter.\n\nRun `python greet.py` to print a greeting.\n",
    "greet.py": '"""Print a friendly greeting."""\n\n\ndef greet(name):\n    return f"Hello, {name}"\n',
    "store.py": '"""Save names to a file."""\n\n\ndef save(names, path):\n    open(path, "w").write("\\n".join(names))\n',
}
CASE = {
    "docs": [{"id": "ops", "title": "Run", "body": "## Run\n\nRun the greeter with python greet.py [README.md:5-5]."}],
    "questions": [{"question": "How do I run the greeter?", "evidence": ["README.md"], "answer": ["greet.py"]},
                  {"question": "Where are names saved?", "evidence": ["store.py"], "answer": ["save"]}],
}


@pytest.fixture
def tiny_bench(tmp_path: Path) -> Path:
    root = tmp_path / "bench"
    for name, text in SAMPLE.items():
        (root / "repos" / "tiny" / name).parent.mkdir(parents=True, exist_ok=True)
        (root / "repos" / "tiny" / name).write_text(text, encoding="utf-8")
    (root / "cases").mkdir()
    (root / "cases" / "tiny.json").write_text(json.dumps(CASE), encoding="utf-8")
    return root


def test_run_reports_bm25_and_skips_hybrid_without_model(tiny_bench, isolated_home):
    report = bench.run(tiny_bench)
    tiny = report["repos"]["tiny"]
    assert tiny["hybrid"] == {"skipped": "embedding model not installed"} == report["overall"]["hybrid"]
    assert tiny["bm25"]["questions"] == 2 and tiny["bm25"]["recall@5"] == 1.0 and tiny["bm25"]["score"] == 1.0
    assert report["environment"]["vector_search"] is False and report["environment"]["questions"] == 2
    assert not ABS_PATH.search(json.dumps(report))
    assert not (isolated_home / "repos.json").exists()  # the benchmark leaves the data directory alone
    assert bench.run(tiny_bench) == report  # deterministic


def test_run_measures_hybrid_with_vectors(tiny_bench, monkeypatch):
    monkeypatch.setattr(index, "embed", lambda texts: np.ones((len(texts), 4), dtype="float32"))
    report = bench.run(tiny_bench)
    assert report["environment"]["vector_search"] is True
    assert report["overall"]["hybrid"]["questions"] == 2 and "mrr" in report["overall"]["bm25"]


def test_run_stops_on_a_bad_case(tiny_bench):
    case = json.loads((tiny_bench / "cases" / "tiny.json").read_text(encoding="utf-8"))
    case["questions"][0]["evidence"] = ["missing.py"]
    (tiny_bench / "cases" / "tiny.json").write_text(json.dumps(case), encoding="utf-8")
    with pytest.raises(ValueError, match="evidence not scanned"):
        bench.run(tiny_bench)
    case["docs"][0]["body"] = "## Run\n\nSee [nowhere.py:1-2]."
    (tiny_bench / "cases" / "tiny.json").write_text(json.dumps(case), encoding="utf-8")
    with pytest.raises(ValueError, match="document ops rejected"):
        bench.run(tiny_bench)


def test_main_writes_report_and_fails_cleanly(tiny_bench, tmp_path, capsys):
    out = tmp_path / "report.json"
    assert bench.main(["--bench-dir", str(tiny_bench), "--out", str(out)]) == 0
    assert json.loads(out.read_text(encoding="utf-8"))["repos"]["tiny"]["bm25"]["questions"] == 2
    with pytest.raises(SystemExit) as stop:
        bench.main(["--bench-dir", str(tmp_path / "nothing")])
    assert stop.value.code == 2 and "no benchmark cases" in capsys.readouterr().err


def test_committed_cases_match_their_samples():
    cases = sorted((bench.BENCH_DIR / "cases").glob("*.json"))
    assert len(cases) >= 3
    suffixes, questions = set(), 0
    for path in cases:
        repo = bench.BENCH_DIR / "repos" / path.stem
        files = {p.relative_to(repo).as_posix(): p for p in repo.rglob("*") if p.is_file()}
        suffixes |= {p.suffix for p in files.values()}
        case = json.loads(path.read_text(encoding="utf-8"))
        assert {d["id"] for d in case["docs"]} <= set(pk.MODEL_DOCS)
        for doc in case["docs"]:
            for m in pk.CITATION.finditer(doc["body"]):
                if "/" in m.group(1) or pk.FILE_EXTENSION.search(m.group(1)):
                    lines = files[m.group(1)].read_text(encoding="utf-8").count("\n")
                    assert int(m.group(3) or m.group(2) or 1) <= lines, (path.stem, m.group(0))
        assert len(case["questions"]) >= 6
        for q in case["questions"]:
            assert set(q["evidence"]) <= set(files) and q["answer"], (path.stem, q["question"])
            questions += 1
    assert questions >= 18 and {".py", ".ts", ".go"} <= suffixes


def test_samples_have_no_secret_shaped_literals():
    from ragpack.redact import redact_text
    for p in (bench.BENCH_DIR / "repos").rglob("*"):
        if p.is_file():
            assert not redact_text(p.read_text(encoding="utf-8"))[1], p.name
            assert not re.search(r"[\w.-]+@[\w-]+\.(com|org|net)\b", p.read_text(encoding="utf-8")), p.name
