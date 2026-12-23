"""Run bundled security scanners and normalize their findings. Never stores secret values."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from ragpack.paths import assets_dir

SEVERITIES = ["critical", "high", "medium", "low", "info"]
_SEMGREP = {"ERROR": "high", "WARNING": "medium", "INFO": "low"}
# Semgrep rules that report hard-coded credentials; their lines are redacted like gitleaks findings.
_SECRET_RULE = re.compile(r"(?i)secrets?\.|hardcoded|hard-coded|-secret|-token|-password|api-key")


def tool_path(name: str) -> str | None:
    for candidate in (assets_dir() / "bin" / f"{name}.exe", assets_dir() / "bin" / name):
        if candidate.is_file():
            return str(candidate)
    return shutil.which(name)


def _run(cmd: list[str], timeout: float, env: dict | None = None, empty_exit: tuple = ()) -> object:
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=max(timeout, 1), env={**os.environ, **(env or {})})
    if r.returncode in empty_exit and not (r.stdout or "").strip():
        return None
    try:
        return json.loads(r.stdout)
    except json.JSONDecodeError:
        raise RuntimeError(f"exit {r.returncode}: {(r.stderr or r.stdout).strip()[:200]}")


def _rel(repo: Path, path: str) -> str:
    p = Path(path)
    try:
        return p.resolve().relative_to(repo.resolve()).as_posix() if p.is_absolute() else p.as_posix()
    except ValueError:
        return p.as_posix()


def run_gitleaks(exe: str, repo: Path, timeout: float) -> list[dict]:
    data = _run([exe, "dir", str(repo), "--report-format", "json", "--report-path", "-",
                 "--redact", "--no-banner", "--exit-code", "0"], timeout) or []
    return [{"tool": "gitleaks", "type": "secret", "severity": "high",
             "path": _rel(repo, f.get("File", "")), "line": f.get("StartLine"),
             "end_line": f.get("EndLine") or f.get("StartLine"),
             "rule": f.get("RuleID"), "message": f.get("Description", "Possible secret"),
             "fix": "Remove the secret from the repository, rotate it, and load it from the environment."}
            for f in data]


def _osv_severity(vuln: dict) -> str:
    sev = str((vuln.get("database_specific") or {}).get("severity", "")).lower()
    return {"moderate": "medium"}.get(sev, sev) if sev in SEVERITIES + ["moderate"] else "medium"


def run_osv(exe: str, repo: Path, timeout: float) -> list[dict]:
    env = {"OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY": str(assets_dir() / "osv-db")}
    data = _run([exe, "scan", "source", "-r", str(repo), "--format", "json",
                 "--offline-vulnerabilities"], timeout, env, empty_exit=(128,)) or {}  # 128: no package sources
    out = []
    for result in data.get("results", []):
        path = _rel(repo, (result.get("source") or {}).get("path", ""))
        for pkg in result.get("packages", []):
            p = pkg.get("package", {})
            for v in pkg.get("vulnerabilities", []):
                out.append({"tool": "osv-scanner", "type": "dependency", "severity": _osv_severity(v),
                            "path": path, "line": None, "end_line": None, "rule": v.get("id"), "package": p.get("name"),
                            "version": p.get("version"), "advisory": v.get("id"),
                            "message": v.get("summary", ""), "fix": "Upgrade to a fixed version."})
    return out


def run_semgrep(exe: str, repo: Path, timeout: float) -> list[dict]:
    rules = assets_dir() / "semgrep-rules"
    if not rules.is_dir():
        raise RuntimeError("no bundled Semgrep rules")
    data = _run([exe, "scan", "--config", str(rules), "--json", "--metrics", "off", "--quiet",
                 str(repo)], timeout) or {}
    return [{"tool": "semgrep", "type": "secret" if _SECRET_RULE.search(r.get("check_id") or "") else "code",
             "severity": _SEMGREP.get(r.get("extra", {}).get("severity", ""), "low"),
             "path": _rel(repo, r.get("path", "")), "line": r.get("start", {}).get("line"),
             "end_line": (r.get("end") or {}).get("line") or r.get("start", {}).get("line"),
             "rule": r.get("check_id"), "message": r.get("extra", {}).get("message", ""),
             "fix": "See the rule documentation."} for r in data.get("results", [])]


RUNNERS = {"gitleaks": run_gitleaks, "osv-scanner": run_osv, "semgrep": run_semgrep}


def scan(repo: Path, checks: list[str], timeout: float) -> tuple[list[dict], list[dict]]:
    """Return (findings, skipped_checks)."""
    findings, skipped = [], []
    for check in checks:
        exe = tool_path(check)
        if not exe:
            skipped.append({"check": check, "reason": "tool not installed"})
            continue
        try:
            findings += RUNNERS[check](exe, repo, timeout)
        except (RuntimeError, subprocess.TimeoutExpired, OSError) as e:
            skipped.append({"check": check, "reason": f"failed: {e}"})
    return findings, skipped


def number(findings: list[dict]) -> list[dict]:
    findings.sort(key=lambda f: (SEVERITIES.index(f["severity"]), f["path"], f.get("line") or 0))
    for i, f in enumerate(findings, 1):
        f["id"] = f"f-{i:03d}"
    return findings


def _cite(f: dict) -> str:
    return f"[{f['path']}:{f['line']}-{f.get('end_line') or f['line']}]" if f.get("line") else f"[{f['path']}]"


def render_security(findings: list[dict], skipped: list[dict]) -> str:
    counts = {s: sum(f["severity"] == s for f in findings) for s in SEVERITIES}
    lines = ["## Summary", "", "| Severity | Findings |", "|---|---|"]
    lines += [f"| {s} | {n} |" for s, n in counts.items()]
    lines += ["", "Values of secrets are never shown; only their location and type.", ""]
    for kind, title in (("secret", "Secrets"), ("dependency", "Vulnerable dependencies"),
                        ("code", "Code findings")):
        rows = [f for f in findings if f["type"] == kind]
        lines += [f"## {title}", ""]
        if not rows:
            lines += ["None found by the checks that ran.", ""]
            continue
        for f in rows:
            pkg = f" `{f['package']}` {f['version']} ({f['advisory']})" if f.get("package") else ""
            lines.append(f"- **{f['severity']}** {f['rule']}{pkg}: {f['message']} Fix: {f['fix']} {_cite(f)}")
        lines.append("")
    lines += ["## Skipped checks", ""]
    lines += [f"- {s['check']}: {s['reason']}" for s in skipped] or ["None."]
    return "\n".join(lines) + "\n"
