"""Standard exports of a scan: findings as SARIF 2.1.0 and a CycloneDX SBOM of the packages osv-scanner found.

SARIF never carries snippets, line text or secret values; fingerprints hash no content and no line
numbers, so they stay stable when lines shift.
"""

import hashlib
from collections import Counter
from pathlib import Path
from urllib.parse import quote

from ragpack import __version__, jsonio, security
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
NO_COMPONENTS = "osv-scanner found no packages"
PURL_TYPES = {"npm": "npm", "PyPI": "pypi", "crates.io": "cargo", "Go": "golang", "Maven": "maven", "NuGet": "nuget",
              "Packagist": "composer", "RubyGems": "gem", "Pub": "pub", "Hex": "hex", "Hackage": "hackage", "CRAN": "cran",
              "ConanCenter": "conan"}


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


def _purl(package: dict) -> str | None:
    """Package URL, written as osv-scanner writes it; None for an ecosystem without a type."""
    kind, name, version = PURL_TYPES.get(package["ecosystem"].split(":")[0]), package["name"], package.get("version")
    if not kind:
        return None
    name = quote(name, safe="") if kind == "npm" else quote(name.replace(":", "/") if kind == "maven" else name, safe="/")
    return f"pkg:{kind}/{name}" + (f"@{quote(version, safe='')}" if version else "")


def sbom(packages: list[dict]) -> dict | None:
    """CycloneDX 1.5 document of the packages of an osv-scanner run; None without any."""
    components, vulnerabilities = {}, {}
    for item in packages:
        p = {"ecosystem": "", **item["package"]}
        if not p.get("name"):
            continue
        purl = _purl(p)
        ref = purl or f"{p['ecosystem']}/{p['name']}@{p.get('version', '')}"
        components[ref] = {"bom-ref": ref, "type": "library", "name": p["name"], "version": p.get("version", ""),
                           **({"purl": purl} if purl else {})}
        for v in item.get("vulnerabilities", []):
            entry = vulnerabilities.setdefault(v["id"], {
                "id": v["id"], "source": {"name": "OSV", "url": f"https://osv.dev/vulnerability/{quote(v['id'])}"},
                "ratings": [{"severity": security.osv_severity(v)}], "description": v.get("summary", ""), "affects": []})
            if {"ref": ref} not in entry["affects"]:
                entry["affects"].append({"ref": ref})
    if not components:
        return None
    return {"$schema": "http://cyclonedx.org/schema/bom-1.5.schema.json", "bomFormat": "CycloneDX", "specVersion": "1.5",
            "version": 1, "components": [components[k] for k in sorted(components)],
            "vulnerabilities": [vulnerabilities[k] for k in sorted(vulnerabilities)]}


def _no_osv(checks: list[str], skipped: list[dict]) -> str | None:
    """Why there is no osv-scanner result, else None."""
    if "osv-scanner" not in checks:
        return "osv-scanner is not in this profile"
    reason = next((s["reason"] for s in skipped if s["check"] in ("osv-scanner", "security")), None)
    return "osv-scanner not installed" if reason == "tool not installed" else reason


def write_exports(pack: Path, repo: Path, checks: list[str], skipped: list[dict], packages: list[dict] | None) -> list[dict]:
    """Write findings.sarif and sbom.cdx.json into the pack; return skipped-check entries to add.
    `packages` is None when the osv-scanner result of the last scan still holds, and its SBOM stays."""
    names = {s["check"] for s in skipped}
    ran = [] if "security" in names else [c for c in checks if c not in names]
    jsonio.write_json(pack / "findings.sarif", sarif(jsonio.read_json(pack / "findings.json", []), ran), indent=1)
    file, reason = pack / "sbom.cdx.json", _no_osv(checks, skipped)
    if packages is None and not reason:
        return [] if file.is_file() else [{"check": "sbom", "reason": NO_COMPONENTS}]
    # Cleaned before sbom() too: the URL encoding of a purl would hide a secret or a path from the redaction.
    doc = None if reason else sbom([{**p, "package": _clean(p["package"], repo)} for p in packages])
    if doc is None:
        file.unlink(missing_ok=True)
        return [{"check": "sbom", "reason": reason or NO_COMPONENTS}]
    jsonio.write_json(file, _clean(doc, repo), indent=1)
    return []
