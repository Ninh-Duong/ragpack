"""Line-level secret redaction. A redacted line becomes [REDACTED:<type>]."""

import re

PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("aws-access-key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("slack-token", re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("openai-key", re.compile(r"\bsk-(proj-)?[A-Za-z0-9]{20,}\b")),
    ("generic-secret", re.compile(
        r"(?i)(password|passwd|secret|token|api[_-]?key|access[_-]?key)\w*\s*[:=]\s*['\"][^'\"\s]{8,}['\"]")),
]


# Absolute local paths: Windows drives, UNC shares, and common Unix home/temp roots.
ABS_PATH = re.compile(r"(?<![\w/])(?:[A-Za-z]:[\\/]|\\\\[\w.$-]+\\|/(?:Users|home|root|tmp|var|private)/)"
                      r"[^\s'\"`<>|)\]]*")


def scrub_paths(text: str, repo=None) -> str:
    """Replace absolute local paths: the repository root becomes '.', anything else '<local-path>'."""
    if repo is not None:
        for form in {str(repo), str(repo).replace("\\", "/")}:
            text = re.sub(re.escape(form) + r"[\\/]?", "./", text, flags=re.I)
    return ABS_PATH.sub("<local-path>", text)


def find_secret(line: str) -> str | None:
    for kind, pattern in PATTERNS:
        if pattern.search(line):
            return kind
    return None


def redact_text(text: str, extra_lines: set[int] | None = None) -> tuple[str, list[dict]]:
    """Redact whole lines. extra_lines are 1-based line numbers flagged by a scanner."""
    extra_lines = extra_lines or set()
    out, hits = [], []
    for i, line in enumerate(text.splitlines(keepends=True), 1):
        kind = find_secret(line) or ("scanner-flagged" if i in extra_lines else None)
        if kind:
            ending = "\n" if line.endswith("\n") else ""
            out.append(f"[REDACTED:{kind}]{ending}")
            hits.append({"line": i, "type": kind})
        else:
            out.append(line)
    return "".join(out), hits
