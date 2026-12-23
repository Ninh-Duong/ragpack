import json

from conftest import FAKE_AWS_KEY

from ragpack import exports, security
from ragpack import pack as pk
from ragpack.paths import pack_dir_for

FINDINGS = [
    {"id": "f-001", "tool": "gitleaks", "type": "secret", "severity": "high", "path": "config.py", "line": 2,
     "end_line": 2, "rule": "aws-access-token", "message": f"AWS key {FAKE_AWS_KEY}", "fix": "rotate"},
    {"id": "f-002", "tool": "osv-scanner", "type": "dependency", "severity": "medium", "path": "requirements.txt",
     "line": None, "end_line": None, "rule": "GHSA-x", "package": "requests", "version": "2.19.0",
     "advisory": "GHSA-x", "message": "Leak of headers", "fix": "Upgrade"},
    {"id": "f-003", "tool": "semgrep", "type": "code", "severity": "low", "path": "src/app/main.py", "line": 5,
     "end_line": 6, "rule": "py.eval", "message": "eval used", "fix": "x"},
    {"id": "f-004", "tool": "semgrep", "type": "code", "severity": "low", "path": "src/app/main.py", "line": 9,
     "end_line": 9, "rule": "py.eval", "message": "eval used", "fix": "x"},
]


def _walk(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)
    else:
        yield obj


def test_sarif_structure():
    log = exports.sarif(FINDINGS, ["gitleaks", "osv-scanner", "semgrep"])
    assert log["version"] == "2.1.0" and log["$schema"].endswith("sarif-2.1.0.json")
    names = [r["tool"]["driver"]["name"] for r in log["runs"]]
    assert names == ["gitleaks", "osv-scanner", "semgrep", "ragpack-builtin"]
    for run in log["runs"]:
        driver = run["tool"]["driver"]
        assert driver["name"] and isinstance(driver["rules"], list)
        assert "%SRCROOT%" in run["originalUriBaseIds"]
        for res in run["results"]:
            assert driver["rules"][res["ruleIndex"]]["id"] == res["ruleId"]
            assert res["level"] in ("error", "warning", "note") and res["message"]["text"]
            loc = res["locations"][0]["physicalLocation"]
            assert loc["artifactLocation"]["uriBaseId"] == "%SRCROOT%"
            assert len(res["partialFingerprints"][exports.FINGERPRINT_KEY]) == 64
    assert log["runs"][3]["results"] == []  # the built-in scan ran and found nothing
    dep = log["runs"][1]["results"][0]
    assert "region" not in dep["locations"][0]["physicalLocation"] and dep["message"]["text"].startswith("requests 2.19.0:")
    code = log["runs"][2]["results"][0]["locations"][0]["physicalLocation"]["region"]
    assert code == {"startLine": 5, "endLine": 6}


def test_sarif_has_no_snippet_or_secret():
    text = json.dumps(exports.sarif(FINDINGS, ["gitleaks"]))
    assert FAKE_AWS_KEY not in text
    assert not {"snippet", "contextRegion"} & {k for k in _walk(exports.sarif(FINDINGS, [])) if isinstance(k, str)}


def test_fingerprints_stable_when_lines_shift():
    def prints(findings):
        log = exports.sarif(findings, [])
        return [r["partialFingerprints"] for run in log["runs"] for r in run["results"]]

    shifted = [{**f, "line": f["line"] + 7 if f["line"] else None} for f in FINDINGS]
    assert prints(FINDINGS) == prints(shifted)
    same_rule = prints(FINDINGS)[-2:]
    assert same_rule[0] != same_rule[1]  # two equal findings in one file differ by ordinal


def test_scan_writes_sarif_and_skips_sbom_without_osv(sample_repo):
    s = pk.scan(sample_repo, "standard")
    pack = pack_dir_for(sample_repo)
    log = json.loads((pack / "findings.sarif").read_text(encoding="utf-8"))
    assert [r["tool"]["driver"]["name"] for r in log["runs"]] == ["ragpack-builtin"]  # no scanner installed
    assert FAKE_AWS_KEY not in json.dumps(log) and log["runs"][0]["results"]
    assert {"check": "sbom", "reason": "osv-scanner not installed"} in s["skipped_checks"]
    assert not (pack / "sbom.cdx.json").exists()


def test_sbom_reasons(tmp_path, monkeypatch):
    assert exports.sbom(tmp_path, ["gitleaks"], 10) == (None, "osv-scanner is not in this profile")
    monkeypatch.setattr(security, "tool_path", lambda name: "osv")
    assert exports.sbom(tmp_path, ["osv-scanner"], 0) == (None, "profile time budget exceeded")
    monkeypatch.setattr(security, "_run", lambda *a, **k: None)
    assert exports.sbom(tmp_path, ["osv-scanner"], 10) == (None, exports.NO_COMPONENTS)
    monkeypatch.setattr(security, "_run", lambda *a, **k: {"bomFormat": "CycloneDX", "components": []})
    assert exports.sbom(tmp_path, ["osv-scanner"], 10) == (None, exports.NO_COMPONENTS)

    def fail(*a, **k):
        raise RuntimeError(f"exit 2: cannot read {tmp_path / 'x'}")

    monkeypatch.setattr(security, "_run", fail)
    doc, reason = exports.sbom(tmp_path, ["osv-scanner"], 10)
    assert doc is None and reason.startswith("failed:") and str(tmp_path) not in reason


def test_scan_writes_scrubbed_sbom(sample_repo, monkeypatch):
    calls = []

    def fake_run(cmd, timeout, env=None, empty_exit=()):
        calls.append(cmd)
        return {"bomFormat": "CycloneDX", "specVersion": "1.5",
                "components": [{"name": "requests", "version": "2.19.0",
                                "evidence": {"occurrences": [{"location": str(sample_repo / "requirements.txt")}]},
                                "properties": [{"name": "note", "value": f"token = '{FAKE_AWS_KEY}'"}]}]}

    monkeypatch.setattr(security, "tool_path", lambda name: "osv" if name == "osv-scanner" else None)
    monkeypatch.setattr(security, "RUNNERS", {**security.RUNNERS, "osv-scanner": lambda exe, repo, t: []})
    monkeypatch.setattr(security, "_run", fake_run)
    s = pk.scan(sample_repo, "standard")
    pack = pack_dir_for(sample_repo)
    text = (pack / "sbom.cdx.json").read_text(encoding="utf-8")
    assert json.loads(text)["specVersion"] == "1.5"
    assert str(sample_repo) not in text and FAKE_AWS_KEY not in text and "requirements.txt" in text
    assert "cyclonedx-1-5" in calls[0] and "--offline" in calls[0]
    assert not any(c["check"] == "sbom" for c in s["skipped_checks"])
    log = json.loads((pack / "findings.sarif").read_text(encoding="utf-8"))
    assert "osv-scanner" in [r["tool"]["driver"]["name"] for r in log["runs"]]
