import json

import pytest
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


def _package(name, ecosystem="PyPI", version="1.0", *ids):
    return {"package": {"name": name, "version": version, "ecosystem": ecosystem},
            "vulnerabilities": [{"id": i, "summary": "bad", "database_specific": {"severity": "HIGH"}} for i in ids]}


def test_sbom_lists_packages_and_what_affects_them():
    packages = [_package("six"), _package("@babel/core", "npm", "7.0.0", "GHSA-1"),
                _package("@babel/core", "npm", "7.1.0", "GHSA-1"), _package("six"),
                _package("org.a:b", "Maven", "1.9"), _package("github.com/a/b", "Go", "3.2.0"),
                _package("toml", "crates.io", "1.2.3+spec"), _package("bash", "Debian:12", "5")]
    doc = exports.sbom(packages)
    assert [c.get("purl") for c in doc["components"]] == [  # as osv-scanner writes them
        None, "pkg:cargo/toml@1.2.3%2Bspec", "pkg:golang/github.com/a/b@3.2.0", "pkg:maven/org.a/b@1.9",
        "pkg:npm/%40babel%2Fcore@7.0.0", "pkg:npm/%40babel%2Fcore@7.1.0", "pkg:pypi/six@1.0"]
    (vulnerability,) = doc["vulnerabilities"]
    assert vulnerability["id"] == "GHSA-1" and vulnerability["ratings"] == [{"severity": "high"}]
    refs = {c["bom-ref"] for c in doc["components"]}
    assert len(vulnerability["affects"]) == 2 and all(a["ref"] in refs for a in vulnerability["affects"])
    assert exports.sbom(list(reversed(packages)))["components"] == doc["components"] and exports.sbom([]) is None


@pytest.mark.parametrize(("checks", "skipped", "reason"), [
    (["gitleaks"], [], "osv-scanner is not in this profile"),
    (["osv-scanner"], [{"check": "security", "reason": "profile time budget exceeded"}], "profile time budget exceeded"),
    (["osv-scanner"], [{"check": "osv-scanner", "reason": "failed: exit 2"}], "failed: exit 2"),
    (["osv-scanner"], [], exports.NO_COMPONENTS)])
def test_sbom_reasons(tmp_path, checks, skipped, reason):
    (tmp_path / "sbom.cdx.json").write_text("{}", encoding="utf-8")
    assert exports.write_exports(tmp_path, tmp_path, checks, skipped, []) == [{"check": "sbom", "reason": reason}]
    assert not (tmp_path / "sbom.cdx.json").exists()


@pytest.fixture
def osv(sample_repo, monkeypatch):
    """A standard scan with only osv-scanner, a fake that names one vulnerable package. Returns its commands."""
    exe = sample_repo.parent / "osv-scanner.exe"
    exe.write_text("1", encoding="utf-8")
    calls = []

    def fake_run(cmd, timeout, env=None, empty_exit=(), cwd=None):
        calls.append(cmd)
        return {"results": [{"source": {"path": str(sample_repo / "requirements.txt")},
                             "packages": [_package("requests", "PyPI", f"token = '{FAKE_AWS_KEY}' {sample_repo}", "GHSA-1")]}]}
    monkeypatch.setattr(security, "tool_path", lambda name: str(exe) if name == "osv-scanner" else None)
    monkeypatch.setattr(security, "_run", fake_run)
    return calls


def _files(pack):
    findings = json.loads((pack / "findings.json").read_text(encoding="utf-8"))
    return [f for f in findings if f["tool"] == "osv-scanner"], (pack / "sbom.cdx.json").read_text(encoding="utf-8")


def test_one_osv_run_gives_findings_and_scrubbed_sbom(sample_repo, osv):
    s = pk.scan(sample_repo, "standard")
    pack = pack_dir_for(sample_repo)
    found, text = _files(pack)
    assert len(osv) == 1 and "--all-packages" in osv[0] and "--offline-vulnerabilities" in osv[0]
    assert [f["rule"] for f in found] == ["GHSA-1"] and json.loads(text)["specVersion"] == "1.5"
    assert json.dumps(str(sample_repo))[1:-1] not in text and FAKE_AWS_KEY not in text
    assert not any(c["check"] == "sbom" for c in s["skipped_checks"])
    log = json.loads((pack / "findings.sarif").read_text(encoding="utf-8"))
    assert "osv-scanner" in [r["tool"]["driver"]["name"] for r in log["runs"]]


def test_osv_result_is_kept_while_only_source_changes(sample_repo, osv):
    pk.scan(sample_repo, "standard")
    pack = pack_dir_for(sample_repo)
    before = _files(pack)
    (sample_repo / "src/app/util.py").write_text("def helper(x):\n    return x * 3\n", encoding="utf-8")
    (sample_repo / "NOTES.md").write_text("note\n", encoding="utf-8")
    s = pk.scan(sample_repo, "standard")
    assert len(osv) == 1 and [f["rule"] for f in _files(pack)[0]] == ["GHSA-1"] and _files(pack)[1] == before[1]
    assert not any(c["check"] in ("sbom", "osv-scanner") for c in s["skipped_checks"])


@pytest.mark.parametrize("change", ["requirements.txt", "setup.py", "new.lock", "go/main.go", "scanner", "database", "sbom"])
def test_osv_runs_again_when_its_input_changed(sample_repo, osv, monkeypatch, change):
    assets = sample_repo.parent / "assets"
    (assets / "osv-db").mkdir(parents=True)
    monkeypatch.setenv("RAGPACK_ASSETS", str(assets))
    pk.scan(sample_repo, "standard")
    target = {"scanner": sample_repo.parent / "osv-scanner.exe", "database": assets / "osv-db" / "all.zip"}.get(
        change, sample_repo / change)
    if change == "sbom":  # deleted by hand
        (pack_dir_for(sample_repo) / "sbom.cdx.json").unlink()
    else:
        target.parent.mkdir(exist_ok=True)
        target.write_text("changed==1\n", encoding="utf-8")
    pk.scan(sample_repo, "standard")
    assert len(osv) == 2 and (pack_dir_for(sample_repo) / "sbom.cdx.json").is_file()


def test_osv_failure_and_unclear_input_are_not_kept(sample_repo, osv, monkeypatch):
    ok = security._run

    def fail(*a, **k):
        raise RuntimeError("exit 2: no database")
    monkeypatch.setattr(security, "_run", fail)
    s = pk.scan(sample_repo, "standard")
    assert {c["check"]: c["reason"] for c in s["skipped_checks"]}["sbom"] == "failed: exit 2: no database"
    monkeypatch.setattr(security, "_run", ok)
    pk.scan(sample_repo, "standard")
    assert len(osv) == 1
    (sample_repo / "osv-scanner.toml").write_text("", encoding="utf-8")  # its exceptions may end on a date
    pk.scan(sample_repo, "standard")
    pk.scan(sample_repo, "standard")
    assert len(osv) == 3
