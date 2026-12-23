"""Line-level secret redaction. A redacted line becomes [REDACTED:<type>]."""

import re

_NAME = (r"(?i)(?:password|passwd|pwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key"
         r"|client[_-]?secret)\w*['\"]?\s*[:=]\s*")
# Unquoted values that are references (shell variables, templates, env lookups, calls) stay readable.
_UNQUOTED = r"(?![$\{%<(])(?![^\s'\"]*(?:os\.environ|os\.getenv|process\.env|\())[^\s'\"]{8,}"

PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("aws-access-key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b")),
    ("slack-token", re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("openai-key", re.compile(r"\bsk-(proj-)?[A-Za-z0-9]{20,}\b")),
    ("stripe-key", re.compile(r"\b[rs]k_(live|test)_[A-Za-z0-9]{16,}")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("npm-token", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
    ("azure-storage-key", re.compile(r"AccountKey=[A-Za-z0-9+/=]{40,}")),
    ("url-credentials", re.compile(r"[a-z][a-z0-9+.-]*://[^:/@\s]+:[^@/\s]{3,}@")),
    ("generic-secret", re.compile(_NAME + r"(?:['\"][^'\"\s]{8,}['\"]|" + _UNQUOTED + ")")),
]
PEM_BEGIN = PATTERNS[0][1]
PEM_END = re.compile(r"-----END [A-Z ]*PRIVATE KEY-----")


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
    """Redact whole lines. extra_lines are 1-based line numbers flagged by a scanner.

    A PEM private-key block is redacted from its BEGIN line through its END line, or to the end of text.
    """
    extra_lines = extra_lines or set()
    out, hits, in_key = [], [], False
    for i, line in enumerate(text.splitlines(keepends=True), 1):
        if in_key or PEM_BEGIN.search(line):
            kind, in_key = "private-key", not PEM_END.search(line)
        else:
            kind = find_secret(line) or ("scanner-flagged" if i in extra_lines else None)
        if kind:
            ending = "\n" if line.endswith("\n") else ""
            out.append(f"[REDACTED:{kind}]{ending}")
            hits.append({"line": i, "type": kind})
        else:
            out.append(line)
    return "".join(out), hits
