"""Line-level secret redaction. A redacted line becomes [REDACTED:<type>].

Lines are split on "\\n" only, as scanners count them, so scanner line numbers always match.
"""

import re

PATTERNS = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----")),
    ("aws-access-key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}")),
    ("slack-token", re.compile(r"\bxox[abpr]-[A-Za-z0-9-]{10,}\b")),
    ("anthropic-key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}")),
    ("openai-key", re.compile(r"\bsk-(proj-)?[A-Za-z0-9]{20,}\b")),
    ("stripe-key", re.compile(r"\b[rs]k_(live|test)_[A-Za-z0-9]{16,}")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("sendgrid-key", re.compile(r"\bSG\.[\w-]{22}\.[\w-]{43}")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")),
    ("npm-token", re.compile(r"\bnpm_[A-Za-z0-9]{36}\b")),
    ("azure-storage-key", re.compile(r"(?i)AccountKey=[A-Za-z0-9+/=]{40,}|[?&]sig=[A-Za-z0-9%+/=]{20,}")),
    ("encoded-private-key", re.compile(r"LS0tLS1CRUdJTi[A-Za-z0-9+/=]{20,}")),  # base64 of "-----BEGIN"
    ("docker-auth", re.compile(r"\"auth\"\s*:\s*\"[A-Za-z0-9+/=]{12,}\"")),
    ("url-credentials", re.compile(r"(?i)\b[a-z][a-z0-9+.-]*://[^:/@\s]*:[^@/\s]{3,}@")),
    ("secret-flag", re.compile(r"(?i)(?:^\s*ENV\s+\w*(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|PASS)\w*"
                               r"|--(?:password|passwd|token|secret|api-key))[\s=]+['\"]?[^\s'\"$]{6,}")),
    ("xml-secret", re.compile(r"(?i)<(\w*(?:password|secret|token|apikey))>[^<\s$][^<]{5,}</\1>")),
]
PEM_BEGIN = PATTERNS[0][1]
PEM_END = re.compile(r"-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----")
KEY_MATERIAL = re.compile(r"^\s*(?:[A-Za-z0-9+/=]{16,}|[\w-]+: .*|=[A-Za-z0-9+/]{4})?\s*$")  # base64, headers

# Assignments of a literal to a secret-looking name: password = "...", api_key: ..., export TOKEN=...
_ASSIGN = re.compile(
    r"(?i)(?:(?:password|passwd|pwd|passphrase|secret|token|credential|api[_-]?key|access[_-]?key"
    r"|private[_-]?key|client[_-]?secret)\w*|(?<![A-Za-z])pass)\b\\?['\"]?\s*[:=]\s*"
    r"(?:\\?(['\"])(?P<quoted>[^'\"\\\n]{8,})\\?\1|(?P<bare>[^\s'\"]{8,}))")
# Unquoted values that only refer to a secret stay readable: variables, templates, environment lookups,
# calls, attribute paths and subscripts (code reading a secret, not the secret itself).
_REFERENCE = re.compile(
    r"^(?:\$\w+|\$\{[^}]*\}|\{\{.*\}\}|%\(\w+\)s|%\w+%|<[\w-]+>"
    r"|.*(?:os\.environ|os\.getenv|process\.env|getenv\().*"
    r"|\d+,?|[a-z]+,?"  # numbers and plain lowercase words (max_tokens=16000, "password: required", "tokens: capacity,")
    r"|[A-Za-z_]\w*(?:\.\w+)*\(.*|[A-Za-z_]\w*(?:\.\w+)+,?|[A-Za-z_][\w.]*\[.*)$")


def _assignment(line: str) -> bool:
    for m in _ASSIGN.finditer(line):
        if m.group("quoted") or not _REFERENCE.match(m.group("bare")):
            return True
    return False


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
    return "generic-secret" if _assignment(line) else None


def lines_of(text: str) -> list[str]:
    """Lines with their endings, split on "\\n" only (form feeds and other breaks stay inside a line)."""
    parts = re.split(r"(?<=\n)", text)
    return parts[:-1] if parts[-1] == "" else parts


def redact_text(text: str, extra_lines: set[int] | None = None) -> tuple[str, list[dict]]:
    """Redact whole lines. extra_lines are 1-based line numbers flagged by a scanner.

    A private-key block is redacted from its BEGIN line through its END line; without an END line the block
    ends at the first line that is not key material, so prose that merely mentions a header stays readable.
    """
    extra_lines = extra_lines or set()
    out, hits, in_key = [], [], False
    for i, line in enumerate(lines_of(text), 1):
        if in_key and not (PEM_END.search(line) or KEY_MATERIAL.match(line)):
            in_key = False
        if in_key or PEM_BEGIN.search(line):
            kind, in_key = "private-key", not PEM_END.search(line)
        else:
            kind = find_secret(line) or ("scanner-flagged" if i in extra_lines else None)
        if kind:
            out.append(f"[REDACTED:{kind}]" + ("\n" if line.endswith("\n") else ""))
            hits.append({"line": i, "type": kind})
        else:
            out.append(line)
    return "".join(out), hits


def redact_value(obj):
    """Redact every string inside a JSON-like value, before it is serialised (escaping hides quotes)."""
    if isinstance(obj, str):
        return redact_text(obj)[0]
    if isinstance(obj, dict):
        return {k: redact_value(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [redact_value(v) for v in obj]
    return obj
