"""Standard exports of a scan: findings as SARIF 2.1.0 and a CycloneDX SBOM from osv-scanner.

SARIF never carries snippets, line text or secret values; fingerprints hash no content and no line
numbers, so they stay stable when lines shift.
"""

import hashlib
import subprocess
from collections import Counter
from pathlib import Path

from ragpack import __version__, jsonio, security
from ragpack.paths import assets_dir
from ragpack.redact import redact_text, scrub_paths

SARIF_VERSION = "2.1.0"
SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
BUILTIN = "builtin"
DRIVERS = {
    "gitleaks": ("gitleaks", "https://github.com/gitleaks/gitleaks"),
    "osv-scanner": ("osv-scanner", "https://github.com/google/osv-scanner"),
    "semgrep": ("semgrep", "https://semgrep.dev"),
    BUILTIN: ("ragpack-builtin", None),
}
LEVELS = {"critical": "error", "high": "error", "medium": "warning", "low": "note", "info": "note"}
FINGERPRINT_KEY = "ragpack/v1"
NO_COMPONENTS = "osv-scanner listed no components (no package manifests, or the bundled OSV database is missing)"


def fingerprint(f: dict, ordinal: int) -> str:
    """SHA-256 of tool, rule, path, package and the finding's ordinal among its equals (line order)."""
    key = "|".join(str(f.get(k) or "") for k in ("tool", "rule", "path", "package")) + f"|{ordinal}"
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


def _result(f: dict, rule_index: int, ordinal: int) -> dict:
    location = {"artifactLocation": {"uri": f["path"], "uriBaseId": "%SRCROOT%"}}
    if f.get("line"):
        location["region"] = {"startLine": f["line"], "endLine": f.get("end_line") or f["line"]}
    pkg = " ".join(filter(None, (f.get("package"), f.get("version")))) + ": " if f.get("package") else ""
    text = redact_text(f"{pkg}{f.get('message') or 'Finding'}".replace("\n", " "))[0]
    return {"ruleId": f.get("rule") or "unknown", "ruleIndex": rule_index, "level": LEVELS[f["severity"]],
            "message": {"text": text}, "locations": [{"physicalLocation": location}],
            "partialFingerprints": {FINGERPRINT_KEY: fingerprint(f, ordinal)},
            "properties": {"severity": f["severity"], "type": f["type"], "ragpackId": f.get("id")}}


def _run(tool: str, findings: list[dict]) -> dict:
    rules = sorted({f.get("rule") or "unknown" for f in findings})
    seen: Counter = Counter()
    results = []
    for f in sorted(findings, key=lambda f: (f["path"], f.get("line") or 0)):
        key = tuple(f.get(k) for k in ("rule", "path", "package"))
        results.append(_result(f, rules.index(f.get("rule") or "unknown"), seen[key]))
        seen[key] += 1
    name, uri = DRIVERS.get(tool, (tool, None))
    driver = {"name": name, "rules": [{"id": r, "shortDescription": {"text": r}} for r in rules]}
    if uri:
        driver["informationUri"] = uri
    if tool == BUILTIN:
        driver["version"] = __version__
    return {"tool": {"driver": driver},
            "originalUriBaseIds": {"%SRCROOT%": {"description": {"text": "Root of the scanned repository"}}},
            "results": results}


def sarif(findings: list[dict], ran: list[str]) -> dict:
    """SARIF 2.1.0 log: one run per tool that ran (empty runs included) plus any tool with findings."""
    tools = list(dict.fromkeys([*ran, BUILTIN, *(f["tool"] for f in findings)]))
    return {"$schema": SARIF_SCHEMA, "version": SARIF_VERSION,
            "runs": [_run(t, [f for f in findings if f["tool"] == t]) for t in tools]}


def _clean(obj, repo):
    """Scrub local paths and redact secrets in every string of a JSON value."""
    if isinstance(obj, str):
        return redact_text(scrub_paths(obj, repo))[0]
    if isinstance(obj, dict):
        return {k: _clean(v, repo) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_clean(v, repo) for v in obj]
    return obj


def sbom(repo: Path, checks: list[str], timeout: float) -> tuple[dict | None, str | None]:
    """Return (CycloneDX 1.5 document, None) or (None, reason it was skipped)."""
    if "osv-scanner" not in checks:
        return None, "osv-scanner is not in this profile"
    exe = security.tool_path("osv-scanner")
    if not exe:
        return None, "osv-scanner not installed"
    if timeout <= 0:
        return None, "profile time budget exceeded"
    env = {"OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY": str(assets_dir() / "osv-db")}
    cmd = [exe, "scan", "source", "-r", str(repo), "--format", "cyclonedx-1-5", "--offline",
           "--all-packages"]  # without it only vulnerable packages are listed
    try:
        data = security._run(cmd, timeout, env, empty_exit=(128,))  # 128: no package sources
    except (RuntimeError, subprocess.TimeoutExpired, OSError) as e:
        return None, scrub_paths(f"failed: {e}", repo)
    if not data or not data.get("components"):  # osv-scanner emits an empty BOM when its offline database is missing
        return None, NO_COMPONENTS
    return _clean(data, repo), None


def write_exports(pack: Path, repo: Path, checks: list[str], skipped: list[dict], timeout: float) -> list[dict]:
    """Write findings.sarif and sbom.cdx.json into the pack; return skipped-check entries to add."""
    names = {s["check"] for s in skipped}
    ran = [] if "security" in names else [c for c in checks if c not in names]
    jsonio.write_json(pack / "findings.sarif", sarif(jsonio.read_json(pack / "findings.json", []), ran), indent=1)
    doc, reason = sbom(repo, checks, timeout)
    if doc is None:
        (pack / "sbom.cdx.json").unlink(missing_ok=True)
        return [{"check": "sbom", "reason": reason}]
    jsonio.write_json(pack / "sbom.cdx.json", doc, indent=1)
    return []
