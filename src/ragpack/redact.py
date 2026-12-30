"""Line-level secret redaction. A redacted line becomes [REDACTED:<type>].

Only the line decides, never its path: text is redacted again after line numbers were added. When in doubt a
value is a secret. A change of the rules must raise PACK_FORMAT_VERSION, so old packs are rescanned in full.

Lines are split on "\\n" only, as scanners count them, so scanner line numbers always match.
"""

import functools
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
    ("azure-storage-key", re.compile(r"(?ai)AccountKey=[A-Za-z0-9+/=]{40,}|[?&]sig=[A-Za-z0-9%+/=]{20,}")),
    ("encoded-private-key", re.compile(r"LS0tLS1CRUdJTi[A-Za-z0-9+/=]{20,}")),  # base64 of "-----BEGIN"
    ("docker-auth", re.compile(r"\"auth\"\s*:\s*\"[A-Za-z0-9+/=]{12,}\"")),
    ("url-credentials", re.compile(r"(?i)\b[a-z][a-z0-9+.-]{0,30}://(?P<user>[^:/@\s]*):(?P<value>[^@/\s]{3,})@")),
    ("secret-flag", re.compile(r"(?i)(?:^(?:\s*\d+:)?\s*ENV\s+\w{0,100}(?:PASSWORD|PASSWD|SECRET|TOKEN|API_?KEY|PASS)\w{0,100}"
                               r"|--(?:password|passwd|token|secret|api-key))[\s=]+['\"]?(?P<value>[^\s'\"$]{6,})")),
    ("xml-secret", re.compile(r"(?i)<(\w*(?:password|secret|token|apikey))>(?P<value>[^<\s$][^<]{5,})</\1>")),
]
PEM_BEGIN = PATTERNS[0][1]
PEM_END = re.compile(r"-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----")
KEY_MATERIAL = re.compile(r"^\s*(?:[A-Za-z0-9+/=]{16,}|[\w-]+: .*|=[A-Za-z0-9+/]{4})?\s*$")  # base64, headers

# Every rule needs one of these in the case-folded line; most lines have none and skip the patterns.
_WORDS = ("pass", "pwd", "secret", "token", "credent", "key", "://", "akia", "asia", "ghp_", "gho_", "ghu_", "ghs_",
          "ghr_", "github_pat_", "xox", "sk-", "k_live_", "k_test_", "aiza", "sg.", "eyj", "npm_", "sig=",
          "ls0tls1crudjti", '"auth"')

# Assignments of a literal to a secret-looking name: password = "...", api_key: ..., export TOKEN=...
# Name and bare value are bounded because a cleared value is searched again (minified files have endless lines).
_ASSIGN = re.compile(
    r"(?i)(?:(?:password|passwd|pwd|passphrase|secret|token|credential|api[_-]?key|access[_-]?key"
    r"|private[_-]?key|client[_-]?secret)\w{0,100}|(?<![A-Za-z])pass)\b\\?['\"]?\s*[:=]\s*"
    r"(?:\\?(['\"])(?P<quoted>[^'\"\\\n]{8,})\\?\1|(?P<bare>[^\s'\"]{8,400}))")
# Unquoted values that only refer to a secret stay readable: variables, templates, environment lookups,
# calls, attribute paths and subscripts (code reading a secret, not the secret itself).
_REFERENCE = re.compile(
    r"^(?:\$[A-Za-z_]\w*|\$\{[^}]*\}|%\(\w+\)s|%\w+%"
    r"|\d+,?|[a-z]+,?"  # numbers and plain lowercase words (max_tokens=16000, "password: required", "tokens: capacity,")
    r"|[A-Za-z_]\w*(?:\.\w+)*\(.*|[A-Za-z_]\w*(?:\.\w+)+,?|[A-Za-z_][\w.]*\[.*)$")
_ENVIRONMENT = ("os.environ", "getenv(", "os.getenv", "process.env")
_DEFAULT = re.compile(r"\$\{[\w.]+:[-=]?[^}\s$]{8,}")  # ${NAME:-value}: the default can be the real secret

# A value that is nothing but a placeholder or a variable (_placeholder also looks at what it holds).
_PLACEHOLDER = re.compile(
    r"<[A-Za-z][\w .-]*>|\$\{[A-Za-z_][\w.]*(?::?-)?\}|\$\{\{[\w\s.-]*\}\}|\{\{[^{}]*\}\}"
    r"|\$[A-Z][A-Z_]*(?!\w)|\$\([^()]*\)|[xX*._-]+(?!\w)")
_LITERAL = re.compile(r"['\"`]|<<<|\b(?:echo|printf)\b")  # inside {{ }} or $( ): the secret itself can be there
_VALUE_END = re.compile(r"[.,;:)\]}`'\"\\]*(?:\s|$)")
_JOINED = re.compile(r"\w|\s*\+|\s*['\"][^\s,;:)\]}'\"]")  # "<TOKEN>" + rest, "<TOKEN>"rest, "<TOKEN>" "rest"
_STANDIN = re.compile(r"(?i)your[ _-]|(?:example|sample|dummy|insert|replace|enter)[ _-].*(?:token|key|credential|here|value)")

# Names chosen by people hold words and sentences too (a passphrase, a login); tokens and keys do not.
_HUMAN = re.compile(r"(?i)pass|pwd|secret|credentials?$")
_ABOUT_CREDENTIALS = re.compile(r"(?i)(?=.*credential)[^:=/|@]*$")  # "Needs credentials in its private config."
_SECRET_WORD = re.compile(r"(?i)token|key|credential")
_NAME_BACK = re.compile(r"[\w.\-/]*")  # read backwards; also secret/deploy-token
_NAME_END = re.compile(r"[\w.-]*")
_ATTRIBUTE = re.compile(r"(?<![\w.])(?:self|this)\.")

_WORD = re.compile(r"[^\W_]+")
_RUN = re.compile(r"[A-Za-z0-9]{8,}")
_HUMP = re.compile(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_VOWEL = re.compile(r"(?i)[aeiouy]|[^\x00-\x7f]")
_CLUSTER = re.compile(r"(?i)[b-df-hj-np-tv-xz]{6}")
_LONG = re.compile(r"[A-Za-z0-9]{8,}")
_CODE = re.compile(r"[,()\[\]{}\\]|\.\w+;$")  # export TOKEN=abc; is a value, token = config.token; is code
_NO_CODE = re.compile(r"[@#!%^&~]|\w\$\w|;.")  # symbols of a password, the next part of a connection string
_HYPHEN = re.compile(r"\w-\w")
_TYPE_PART = re.compile(r"[A-Z][a-z]{3,}")
_NAMES_SECRET = re.compile(r"(?i)pass|pwd|secret|token|key|credential")
_IDENTIFIER = re.compile(r"(?:[a-z_]+\.)*(?:[a-z_]+(?:[A-Z][a-z]+)*|[A-Z][A-Z_]*)(?=[,)]+$)")

# Text that carries a secret although it reads like words.
_AUTH_HEADER = re.compile(r"(?i)\b(?:bearer|basic|bot)\s+\S{8,}\s*$")
_LOGIN_PAIR = re.compile(r"\W*\b[\w.@-]+\s*[:/|]\s*[\w.@-]+\W*$")  # admin / letmein
_SEED_PHRASE = re.compile(r"\s*[a-z]{3,8}(?:\s+[a-z]{3,8}){11,}\s*$")  # recovery words of a wallet

_EXAMPLE_USER = re.compile(r"(?i)<?(?:user|username|usr|login|name)>?")
_EXAMPLE_PASSWORD = re.compile(r"(?i)<?(?:pass|password|passwd|pwd|secret|token)>?")
_MORE_PASSWORD = re.compile(r"[^\s/'\"]*@")


def _suspicious(line: str) -> bool:
    low = line.casefold()
    return any(word in low for word in _WORDS)


def _random_run(text: str, size: int = 10) -> bool:
    """A long run mixing letters and digits, as keys have."""
    return any(len(run) >= size and not run.isalpha() and not run.isdigit() for run in _RUN.findall(text))


@functools.lru_cache(maxsize=1 << 15)  # minified lines repeat the same names many times
def _readable_word(run: str) -> bool:
    """A run of letters and digits that a random value is very unlikely to look like."""
    if run.isdigit():
        return len(run) <= 6
    if len(run) > 60 or any(c.isdigit() for c in run):
        return False
    parts = _HUMP.split(run)
    if len(run) >= 8 and len(run) / len(parts) < 3:
        return False
    return all(len(p) <= 20 and not _CLUSTER.search(p) and (len(p) < 5 or _VOWEL.search(p)) for p in parts)


def _readable(value: str) -> bool:
    return all(_readable_word(run) for run in _WORD.findall(value))


def _placeholder(m: re.Match | None) -> bool:
    """A real token can stand in the brackets too: long words must be readable, a template holds no literal."""
    if not m:
        return False
    text = m.group()
    if not text.startswith(("<", "{{", "${{", "$(")):
        return True
    if text[0] != "<" and (_LITERAL.search(text) or _random_run(text, 8)):
        return False
    return all(len(w) < 10 or _readable_word(w) for w in _WORD.findall(text))


def _placeholder_at(line: str, start: int) -> bool:
    """The whole value starting here, quoted or not, is a placeholder."""
    m = _PLACEHOLDER.match(line, start)
    if not _placeholder(m):
        return False
    quote = line[start - 1] if start and line[start - 1] in "'\"" else ""
    return line.startswith(quote, m.end()) and bool(_VALUE_END.match(line, m.end()))


def _harmless_text(value: str, human: bool) -> bool:
    """A quoted value: a placeholder, or for names made by machines a stand-in or a text of several words."""
    if m := _PLACEHOLDER.fullmatch(value.strip()):  # one that holds a literal is no text for people either
        return _placeholder(m)
    words = _WORD.findall(value)
    if human or not _readable(value) or any(len(w) > 5 and w.isdigit() for w in words):  # recovery codes
        return False
    if _AUTH_HEADER.search(value) or _LOGIN_PAIR.match(value) or _SEED_PHRASE.match(value):
        return False
    return bool(_STANDIN.match(value)) or (" " in value.strip() and any(len(w) >= 5 and w.isalpha() for w in words))


def _like_code(value: str) -> bool:
    """Starts as code does and its brackets pair up; the line may open or close more of them around the value."""
    if not re.match(r"[\w(\[{\\]", value):
        return False
    lead, tail, opened = len(value) - len(value.lstrip("([{")), len(value.rstrip(")]},;")), []
    for i, c in enumerate(value):
        if c in "([{":
            opened.append(i)
        elif c in ")]}":
            if not opened and i < tail or opened and value[opened.pop()] + c not in ("()", "[]", "{}"):
                return False
    return all(i < lead for i in opened)


def _expression(name: str, value: str) -> bool:
    """An unquoted value of a name made by machines that is code: a variable, a count, a pattern."""
    if len(value) > 200 or _NO_CODE.search(value) or not _like_code(value):
        return False
    count = name.lower().endswith("tokens")
    if not (count or _CODE.search(value) or _ATTRIBUTE.search(name)):
        return False
    if _HYPHEN.search(value) or _LOGIN_PAIR.match(value):  # a-b is a value in YAML, seldom a subtraction
        return False
    return bool(_SECRET_WORD.search(value) or not _LONG.search(value)) and _readable(value)


def _type_name(value: str, before: str, after: str) -> bool:
    """token: ActivityCall, (an annotation; a value in a settings file has no such ending)."""
    if before.rstrip()[-1:] != ":" or not (value[-1] in ",)" or re.match(r"\s*=", after)):
        return False
    parts = _HUMP.split(value.rstrip(",)"))
    return len(parts) > 1 and all(_TYPE_PART.fullmatch(p) and _VOWEL.search(p) for p in parts)


def _keyword_argument(line: str, start: int, value: str) -> bool:
    """password=db_password) in code. Inside a string it can be a connection string, so it is not cleared there."""
    if start > 5000 or not re.match(r"\w=", line[max(start - 2, 0):start]):  # far into a minified line: in doubt
        return False
    m = _IDENTIFIER.match(value)
    if not m or not _NAMES_SECRET.search(m.group().rsplit(".", 1)[-1]) or not _readable(value):
        return False
    return not (line.count('"', 0, start) % 2 or line.count("'", 0, start) % 2)


def _refers(value: str) -> bool:
    if value[:1] in ("$", "%") and _random_run(value):  # a password can start with $ too
        return False
    return bool(_REFERENCE.match(value)) or any(call in value for call in _ENVIRONMENT)


def _harmless_code(line: str, m: re.Match, name: str, human: bool) -> bool | int:
    value, start = m.group("bare"), m.start("bare")
    if _DEFAULT.match(value):
        return False
    if _refers(value):
        return _REFERS
    if _placeholder_at(line, start):
        return True
    in_url = _PLACEHOLDER.match(value) if "//" in name else None  # https://x-access-token:${TOKEN}@host
    if _placeholder(in_url) and value.startswith("@", in_url.end()):
        return True
    if value[0] == "`" and value.count("`") == 2:  # judged like the same value without backticks
        inner, tail = value[1:].split("`")
        if not tail.strip(".,;:)"):
            if _placeholder(_PLACEHOLDER.fullmatch(inner)) or _refers(inner):
                return not _DEFAULT.match(inner)
            value = inner + tail
    if human:
        return _keyword_argument(line, start, value)
    return _expression(name, value) or _type_name(value, line[m.start():start], line[m.end():m.end() + 20])


def _harmless_assignment(line: str, m: re.Match) -> bool | int:
    before = _NAME_BACK.match(line[max(m.start() - 200, 0):m.start()][::-1]).group()[::-1]
    name = before + _NAME_END.match(line, m.start()).group()
    human = bool(_HUMAN.search(name))
    if m.group("quoted") is None:
        return _harmless_code(line, m, name, human)
    value = m.group("quoted")
    if len(value.split()) >= 4 and name.lower().endswith(("credential", "credentials")):
        human = not _ABOUT_CREDENTIALS.match(value)
    return not _JOINED.match(line, m.end()) and _harmless_text(value, human)


def _harmless_url(line: str, m: re.Match) -> bool:
    """Example words for both, or a placeholder password. The user can be the token, so it must be readable."""
    user, password = m.group("user"), m.group("value")
    if _MORE_PASSWORD.match(line, m.end()):  # the password itself holds an @
        return False
    if _EXAMPLE_USER.fullmatch(user) and _EXAMPLE_PASSWORD.fullmatch(password):
        return True
    known_user = _placeholder(_PLACEHOLDER.fullmatch(user)) or _readable(re.sub(r"\d{1,2}$", "", user))
    return known_user and _placeholder(_PLACEHOLDER.fullmatch(password))


def _harmless_flag(line: str, m: re.Match) -> bool:
    if not m.group().startswith("--") and "=" in line[m.end():]:  # ENV A=<x> B=... sets several variables
        return False
    return _placeholder_at(line, m.start("value"))


_REFERS = 2  # an unquoted reference: the rest of such a line was always readable
_HARMLESS = {
    "url-credentials": _harmless_url, "secret-flag": _harmless_flag,
    "xml-secret": lambda line, m: _placeholder(_PLACEHOLDER.fullmatch(m.group("value").strip())),
}


def _found(pattern: re.Pattern, harmless, line: str) -> bool:
    """Any match that is not harmless. The search goes on inside a cleared value: it can hold a real secret.
    A random value beside a cleared one (a comment, a fallback, a second argument) keeps the line hidden."""
    at, cleared = 0, False
    while m := pattern.search(line, at):
        verdict = harmless(line, m)
        if not verdict:
            return True
        cleared = cleared or verdict is not _REFERS
        at = m.start(m.lastgroup)
    return cleared and _random_run(line)


def former_kind(line: str) -> str | None:
    """What the rules before pack format 1.5 called a line they hid; its hash in an old pack holds this name."""
    for kind, pattern in PATTERNS:
        if pattern.search(line):
            return kind
    hidden = any(m.group("quoted") or not _refers(m.group("bare")) for m in _ASSIGN.finditer(line))
    return "generic-secret" if hidden else None


# Absolute local paths: Windows drives (also as Git Bash and WSL write them), UNC shares, Unix home/temp roots.
# A user name may hold spaces when a slash follows; common words and, with "/", lowercase words end it (prose).
_USER = r"[^\s\\/:*?\"'<>|`)\]]+"
_SPACED_USER = (
    rf"[A-Za-z]:\\{{1,2}}(?i:Users|Documents and Settings)\\{{1,2}}{_USER}"
    rf"(?: (?!(?:and|or|in|to|at|from|is|on|the|with|for|of)\b){_USER}){{0,3}}(?=\\)"
    rf"|(?:[A-Za-z]:|/mnt/[a-z]|/cygdrive/[a-z]|/[A-Za-z])?/(?:Users|home)/{_USER}"
    rf"(?: (?=[A-Z0-9]|[^\x00-\x7f]){_USER}){{1,3}}(?=/)")
ABS_PATH = re.compile(rf"(?<![\w/])(?:{_SPACED_USER}|[A-Za-z]:[\\/]|\\\\[\w.$-]+\\|/(?:mnt|cygdrive)/[a-z]/"
                      r"|(?:/[A-Za-z])?/(?:Users|home|root|tmp|var|private)/)[^\s'\"`<>|)\]]*")


def scrub_paths(text: str, repo=None) -> str:
    """Replace absolute local paths: the repository root becomes '.', anything else '<local-path>'."""
    if repo is not None:
        for form in {str(repo), str(repo).replace("\\", "/")}:
            text = re.sub(re.escape(form) + r"[\\/]?", "./", text, flags=re.I)
    return ABS_PATH.sub("<local-path>", text)


def find_secret(line: str) -> str | None:
    if not _suspicious(line):
        return None
    for kind, pattern in PATTERNS:
        harmless = _HARMLESS.get(kind)
        if _found(pattern, harmless, line) if harmless else pattern.search(line):
            return kind
    return "generic-secret" if _found(_ASSIGN, _harmless_assignment, line) else None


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


# Only addresses and numbers written for people: git@host, name@1.2.3 and example.com are none.
_EMAIL = re.compile(r"(?i)(?<![\w.+%-])(?!git@)[\w.+%-]{1,64}@(?!(?:[\w-]+\.)*(?:example|test|invalid|localhost)\b)"
                    r"(?:[a-z0-9-]+\.)+[a-z]{2,24}(?![\w@-])")
_PHONE = re.compile(r"(?<![\w.+/-])(?:\+\d{1,3}(?:[ .-]?\(?\d{1,4}\)?){2,5}|\(0\d{1,3}\) ?\d{3,4}[ .-]?\d{3,4}"
                    r"|0\d{2,3}([ .-])\d{3}\1\d{3,4}|(?!0123456789)0[1-9]\d{7,8})(?![\w/-]|\.\d)")


def mask_personal(text: str) -> str:
    """E-mail addresses and phone numbers become <email> and <phone>; the rest of the line stays readable."""
    text = _EMAIL.sub("<email>", text) if "@" in text else text
    return _PHONE.sub(lambda m: "<phone>" if 9 <= sum(c.isdigit() for c in m[0]) <= 15 else m[0], text)


def clean(text: str) -> str:
    """Text that may leave ragpack: secrets redacted, personal data masked. Never for hashes of cited lines, which
    must not change with these rules."""
    return mask_personal(redact_text(text)[0])


def redact_value(obj):
    """Clean every string inside a JSON-like value, before it is serialised (escaping hides quotes)."""
    if isinstance(obj, str):
        return clean(obj)
    if isinstance(obj, dict):
        return {k: redact_value(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [redact_value(v) for v in obj]
    return obj
