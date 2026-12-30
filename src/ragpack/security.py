"""Run bundled security scanners and normalize their findings. Never stores secret values."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from ragpack import __version__, ingest, programs
from ragpack.paths import assets_dir
from ragpack.progress import Progress

SEVERITIES = ["critical", "high", "medium", "low", "info"]
_SEMGREP = {"ERROR": "high", "WARNING": "medium", "INFO": "low"}
# Semgrep rules that report hard-coded credentials; their lines are redacted like gitleaks findings.
GENERAL_RULES = {"generic-secret", "secret-flag", "xml-secret", "url-credentials"}
_TEST_PATH = re.compile(  # stricter than codemap.role: a settings file of a test environment is no test
    r"(?i)(?:(?:^|.*/)(?:tests?|__tests__|testdata)/.*|(?:.*/)?(?:test_[^/]*|[^/]*(?:_test|\.test|\.spec)))"
    r"\.(?:py|pyi|[cm]?[jt]sx?|vue|svelte|go|java|kts?|scala|groovy|rb|php|cs|fs|vb|rs|c|h|cc|cpp|cxx|hpp|mm?|swift|dart"
    r"|lua|pl|exs?|erl|cljs?|hs|jl)")
# Files osv-scanner takes no package from. Not here: setup.py, and Go, whose code it analyses when Go is installed.
_NO_PACKAGES = re.compile(r"(?i).*\.(?:pyi?|[cm]?[jt]sx?|vue|svelte|css|scss|html|java|kt|php|cs|rs|c|h|cc|cpp|hpp|swift|md)")
MAX_ALLOWLIST = 1000  # ignored folders passed to gitleaks
_SECRET_RULE = re.compile(r"(?i)secrets?\.|hardcoded|hard-coded|-secret|-token|-password|api-key")


def tool_path(name: str) -> str | None:
    for candidate in (assets_dir() / "bin" / f"{name}.exe", assets_dir() / "bin" / name):
        if candidate.is_file():
            return str(candidate)
    return next(iter(programs.find((f"{name}.exe", name))), None)


def _run(cmd: list[str], timeout: float, env: dict | None = None, empty_exit: tuple = (), cwd=None) -> object:
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=max(timeout, 1), env={**programs.git_env(), **(env or {})}, cwd=cwd)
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


def _dir_pattern(folder: str) -> str:
    """RE2 pattern for a repository-relative folder and everything below it, with either path separator."""
    sep = r"[/\\]"
    escaped = re.escape(folder).replace("\\ ", " ")  # RE2 rejects an escaped space
    return r"^(?:\./)?" + escaped.replace("/", sep) + f"(?:{sep}|$)"


def _gitleaks_config(repo: Path, ignored: list[str]) -> str | None:
    """A temporary config that extends the default (or the repository's own) and allowlists ignored folders.

    gitleaks runs from the repository folder on ".", so each pattern is anchored at the repository root.
    """
    if not ignored:
        return None
    q = "'" * 3  # TOML literal string: backslashes stay as written
    own = repo / ".gitleaks.toml"
    extend = f"path = {q}{own}{q}" if own.is_file() else "useDefault = true"
    paths = ",\n  ".join(q + _dir_pattern(d) + q for d in ignored[:MAX_ALLOWLIST])
    fd, name = tempfile.mkstemp(prefix="ragpack-gitleaks-", suffix=".toml")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f'[extend]\n{extend}\n\n[[allowlists]]\ndescription = "ragpack: git-ignored folders"\n'
                f"paths = [\n  {paths}\n]\n")
    return name


def run_gitleaks(exe: str, repo: Path, timeout: float, ignored: list[str] = ()) -> list[dict]:
    config = _gitleaks_config(repo, list(ignored))
    try:
        data = _run([exe, "dir", ".", *(["-c", config] if config else []), "--report-format", "json",
                     "--report-path", "-", "--redact", "--no-banner", "--exit-code", "0"], timeout, cwd=str(repo)) or []
    finally:
        if config:
            Path(config).unlink(missing_ok=True)
    return [{"tool": "gitleaks", "type": "secret", "severity": "high",
             "path": _rel(repo, f.get("File", "")), "line": f.get("StartLine"),
             "end_line": f.get("EndLine") or f.get("StartLine"),
             "rule": f.get("RuleID"), "message": f.get("Description", "Possible secret"),
             "fix": "Remove the secret from the repository, rotate it, and load it from the environment."}
            for f in data]


def osv_severity(vuln: dict) -> str:
    sev = str((vuln.get("database_specific") or {}).get("severity", "")).lower()
    return {"moderate": "medium"}.get(sev, sev) if sev in SEVERITIES + ["moderate"] else "medium"


def osv_key(repo: Path) -> str | None:
    """Hash of all that an osv-scanner run depends on: scanner, database and every file that can name a package.
    None when that cannot be told: a nested repository, or settings whose exceptions end on a date."""
    exe = tool_path("osv-scanner")
    if not exe:
        return None
    h = hashlib.sha256(__version__.encode())
    database = assets_dir() / "osv-db"
    for p in [Path(exe), *sorted(p for p in database.rglob("*") if p.is_file())]:
        st = p.stat()
        h.update(f"{p}|{st.st_size}|{st.st_mtime_ns}\n".encode())
    for name in sorted(set(ingest.git(repo, "ls-files", "-co", "--exclude-standard", "-z").split("\0")) - {""}):
        path, base = repo / name, name.rsplit("/", 1)[-1].lower()
        if path.is_dir() or base == "osv-scanner.toml":
            return None
        if path.is_file() and (base == "setup.py" or not _NO_PACKAGES.fullmatch(base)):
            with path.open("rb") as f:
                h.update(f"{name}|{hashlib.file_digest(f, 'sha256').hexdigest()}\n".encode())
    return h.hexdigest()


def run_osv(exe: str, repo: Path, timeout: float, packages: list | None = None) -> list[dict]:
    """Vulnerable packages as findings. `packages` receives every package of the run, for the SBOM."""
    env = {"OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY": str(assets_dir() / "osv-db")}
    data = _run([exe, "scan", "source", "-r", str(repo), "--format", "json",
                 "--offline-vulnerabilities", "--all-packages"], timeout, env, empty_exit=(128,)) or {}  # 128: no package sources
    out = []
    for result in data.get("results", []):
        path = _rel(repo, (result.get("source") or {}).get("path", ""))
        for pkg in result.get("packages", []):
            p = pkg.get("package", {})
            if packages is not None:
                packages.append(pkg)
            for v in pkg.get("vulnerabilities", []):
                out.append({"tool": "osv-scanner", "type": "dependency", "severity": osv_severity(v),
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


def scan(repo: Path, checks: list[str], timeout: float, ignored: list[str] = (),
         packages: list | None = None, progress: Progress | None = None) -> tuple[list[dict], list[dict]]:
    """Return (findings, skipped_checks). All checks share one deadline `timeout` seconds from now;
    `ignored` lists git-ignored folders that gitleaks must not walk; `packages` is filled by osv-scanner."""
    deadline = time.monotonic() + timeout
    findings, skipped, progress = [], [], progress or Progress()

    def skip(check: str, reason: str) -> None:
        skipped.append({"check": check, "reason": reason})
        progress.scan(check, "skipped")

    for check in checks:
        exe, left = tool_path(check), deadline - time.monotonic()
        if not exe:
            skip(check, "tool not installed")
            continue
        if left < 1:
            skip(check, "profile time budget exceeded")
            continue
        progress.scan(check, "running")
        try:
            extra = {"gitleaks": {"ignored": ignored}, "osv-scanner": {"packages": packages}}.get(check, {})
            findings += RUNNERS[check](exe, repo, left, **extra)
            progress.scan(check, "ok")
        except subprocess.TimeoutExpired:
            skip(check, "stopped at the profile time budget")
        except (RuntimeError, OSError) as e:
            skip(check, f"failed: {e}")
    return findings, skipped


def mark_tests(findings: list[dict]) -> list[dict]:
    """Mark findings in test files. The general rules judge the name next to a value, and tests are full of made-up
    values, so there their severity is low; the lines stay hidden and known key formats keep their severity."""
    for f in findings:
        if _TEST_PATH.fullmatch(f["path"]):
            f["test_file"] = True
            if f["tool"] == "builtin" and f["rule"] in GENERAL_RULES:
                f["severity"] = "low"
    return findings


def number(findings: list[dict]) -> list[dict]:
    findings.sort(key=lambda f: (SEVERITIES.index(f["severity"]), f["path"], f.get("line") or 0))
    for i, f in enumerate(findings, 1):
        f["id"] = f"f-{i:03d}"
    return findings


def _cite(f: dict) -> str:
    return f"[{f['path']}:{f['line']}-{f.get('end_line') or f['line']}]" if f.get("line") else f"[{f['path']}]"


def render_security(findings: list[dict], skipped: list[dict]) -> str:
    counts = {s: sum(f["severity"] == s for f in findings) for s in SEVERITIES}
    lines = ["What the security checks found: possible secrets, vulnerable dependencies and code findings.", "",
             "## Summary", "", "| Severity | Findings |", "|---|---|"]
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
            label = " (test file)" if f.get("test_file") else ""
            lines.append(f"- **{f['severity']}** {f['rule']}{label}{pkg}: {f['message']} Fix: {f['fix']} {_cite(f)}")
        lines.append("")
    lines += ["## Skipped checks", ""]
    lines += [f"- {s['check']}: {s['reason']}" for s in skipped] or ["None."]
    return "\n".join(lines) + "\n"
