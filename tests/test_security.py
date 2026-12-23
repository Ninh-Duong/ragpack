import json
import subprocess
from pathlib import Path

from ragpack import security


class Done:
    def __init__(self, out, rc=0):
        self.stdout, self.stderr, self.returncode = json.dumps(out), "", rc


def test_findings_normalized(sample_repo, monkeypatch):
    outputs = {
        "gitleaks": [{"File": str(sample_repo / "config.py"), "StartLine": 2, "RuleID": "aws-access-token",
                      "Description": "AWS key", "Secret": "REDACTED"}],
        "osv-scanner": {"results": [{"source": {"path": str(sample_repo / "requirements.txt")},
                                     "packages": [{"package": {"name": "requests", "version": "2.19.0"},
                                                   "vulnerabilities": [{"id": "GHSA-x", "summary": "bad",
                                                                        "database_specific": {"severity": "MODERATE"}}]}]}]},
    }
    monkeypatch.setattr(security, "tool_path", lambda name: name if name in outputs else None)
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: Done(outputs[cmd[0]], 1))
    findings, skipped = security.scan(sample_repo, ["gitleaks", "osv-scanner", "semgrep"], 10)
    secret = next(f for f in findings if f["type"] == "secret")
    dep = next(f for f in findings if f["type"] == "dependency")
    assert secret["path"] == "config.py" and secret["line"] == 2 and "Secret" not in secret
    assert dep["package"] == "requests" and dep["advisory"] == "GHSA-x" and dep["severity"] == "medium"
    assert skipped == [{"check": "semgrep", "reason": "tool not installed"}]


def test_failed_tool_is_skipped(sample_repo, monkeypatch):
    monkeypatch.setattr(security, "tool_path", lambda name: name)

    class Bad:
        stdout, stderr, returncode = "not json", "crash", 2
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: Bad())
    findings, skipped = security.scan(sample_repo, ["gitleaks"], 10)
    assert findings == [] and skipped[0]["reason"].startswith("failed")


def test_osv_without_package_sources_is_not_skipped(sample_repo, monkeypatch):
    monkeypatch.setattr(security, "tool_path", lambda name: name)

    class NoSources:
        stdout, stderr, returncode = "", "No package sources found", 128
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: NoSources())
    findings, skipped = security.scan(sample_repo, ["osv-scanner"], 10)
    assert findings == [] and skipped == []


def test_render_security_lists_skipped():
    findings = security.number([{"tool": "builtin", "type": "secret", "severity": "high", "path": "a.py",
                                 "line": 3, "rule": "aws-access-key", "message": "Possible secret", "fix": "Rotate."}])
    md = security.render_security(findings, [{"check": "semgrep", "reason": "tool not installed"}])
    assert "[a.py:3-3]" in md and "semgrep: tool not installed" in md and findings[0]["id"] == "f-001"


def _scan_one(sample_repo, monkeypatch, tool, out):
    monkeypatch.setattr(security, "tool_path", lambda name: name)
    monkeypatch.setattr(subprocess, "run", lambda cmd, **kw: Done(out))
    findings, skipped = security.scan(sample_repo, [tool], 10)
    assert skipped == []
    return findings


def test_gitleaks_records_end_line(sample_repo, monkeypatch):
    out = [{"File": "key.py", "StartLine": 3, "EndLine": 7, "RuleID": "private-key"},
           {"File": "a.py", "StartLine": 5, "RuleID": "generic"}]
    multi, single = _scan_one(sample_repo, monkeypatch, "gitleaks", out)
    assert (multi["line"], multi["end_line"]) == (3, 7)
    assert (single["line"], single["end_line"]) == (5, 5)


def test_semgrep_records_end_line(sample_repo, monkeypatch, tmp_path):
    (tmp_path / "semgrep-rules").mkdir()
    monkeypatch.setattr(security, "assets_dir", lambda: tmp_path)
    out = {"results": [{"path": "a.py", "start": {"line": 2}, "end": {"line": 4}, "check_id": "r",
                        "extra": {"severity": "WARNING", "message": "m"}},
                       {"path": "b.py", "start": {"line": 9}, "check_id": "r", "extra": {}}]}
    multi, single = _scan_one(sample_repo, monkeypatch, "semgrep", out)
    assert (multi["line"], multi["end_line"]) == (2, 4)
    assert (single["line"], single["end_line"]) == (9, 9)


def test_osv_end_line_is_none(sample_repo, monkeypatch):
    out = {"results": [{"source": {"path": "requirements.txt"},
                        "packages": [{"package": {"name": "requests", "version": "2.19.0"},
                                      "vulnerabilities": [{"id": "GHSA-x", "summary": "bad"}]}]}]}
    (dep,) = _scan_one(sample_repo, monkeypatch, "osv-scanner", out)
    assert dep["line"] is None and dep["end_line"] is None


def test_render_security_cites_line_range():
    findings = security.number([{"tool": "gitleaks", "type": "secret", "severity": "high", "path": "k.py",
                                 "line": 3, "end_line": 7, "rule": "private-key", "message": "Key",
                                 "fix": "Rotate."}])
    assert "[k.py:3-7]" in security.render_security(findings, [])


def test_scanners_share_one_deadline(sample_repo, monkeypatch):
    given = []

    def slow(exe, repo, timeout, **_):
        given.append(timeout)
        import time
        time.sleep(1.2)
        return []
    monkeypatch.setattr(security, "tool_path", lambda name: name)
    for name in security.RUNNERS:
        monkeypatch.setitem(security.RUNNERS, name, slow)
    findings, skipped = security.scan(sample_repo, ["gitleaks", "osv-scanner", "semgrep"], 3)
    assert len(given) == 2 and given[0] <= 3 and given[1] <= 3 - 1.2 + 0.1
    assert skipped == [{"check": "semgrep", "reason": "profile time budget exceeded"}]


def test_scanner_timeout_reports_budget(sample_repo, monkeypatch):
    monkeypatch.setattr(security, "tool_path", lambda name: name)

    def timeout(cmd, **kw):
        raise subprocess.TimeoutExpired(cmd, kw.get("timeout"))
    monkeypatch.setattr(subprocess, "run", timeout)
    _, skipped = security.scan(sample_repo, ["gitleaks"], 10)
    assert skipped == [{"check": "gitleaks", "reason": "stopped at the profile time budget"}]


def _gitleaks_call(repo, monkeypatch, ignored):
    seen = {}

    def run(cmd, **kw):
        seen["cmd"], seen["cwd"] = cmd, kw.get("cwd")
        if "-c" in cmd:
            seen["config"] = open(cmd[cmd.index("-c") + 1], encoding="utf-8").read()
        return Done([])
    monkeypatch.setattr(subprocess, "run", run)
    security.run_gitleaks("gitleaks", repo, 10, ignored)
    return seen


def test_gitleaks_skips_ignored_dirs(sample_repo, monkeypatch):
    seen = _gitleaks_call(sample_repo, monkeypatch, ["build", "out/gen"])
    assert seen["cwd"] == str(sample_repo) and seen["cmd"][1:3] == ["dir", "."]
    config = seen["config"]
    assert "useDefault = true" in config and "[[allowlists]]" in config
    assert r"'''^(?:\./)?build(?:[/\\]|$)'''" in config and r"out[/\\]gen" in config
    assert not Path(seen["cmd"][seen["cmd"].index("-c") + 1]).exists()  # temporary config removed


def test_gitleaks_extends_repository_config(sample_repo, monkeypatch):
    (sample_repo / ".gitleaks.toml").write_text("title = 'own'\n", encoding="utf-8")
    config = _gitleaks_call(sample_repo, monkeypatch, ["build"])["config"]
    assert "useDefault" not in config and ".gitleaks.toml'''" in config


def test_gitleaks_without_ignored_dirs_uses_no_config(sample_repo, monkeypatch):
    assert "-c" not in _gitleaks_call(sample_repo, monkeypatch, [])["cmd"]
