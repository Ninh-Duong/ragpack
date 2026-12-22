import json
import subprocess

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
