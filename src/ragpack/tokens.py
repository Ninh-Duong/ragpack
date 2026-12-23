"""Token counts and budgets: the bundled embedding model's tokenizer, else a deterministic estimate.

The tokenizer is the `tokenizer.json` that ships with the bundled model (read with the `tokenizers`
package fastembed already installs). Without it, a token is estimated as four characters.
"""

import math
import re

from ragpack.paths import assets_dir

TOKENIZER_NAME = "BAAI/bge-small-en-v1.5"
ESTIMATE_NAME = "estimate-chars/4"
CHARS_PER_TOKEN = 4
_cache: dict = {}


def _tokenizer():
    """The bundled tokenizer, or None (no model asset, no tokenizers package, unreadable file)."""
    key = str(assets_dir())
    if key not in _cache:
        _cache[key] = None
        files = sorted((assets_dir() / "models").glob("**/tokenizer.json"))
        if files:
            try:
                from tokenizers import Tokenizer
                tok = Tokenizer.from_file(str(files[0]))
                tok.no_truncation()  # the model file caps at 512 tokens; counts must not
                tok.no_padding()
                _cache[key] = tok
            except Exception:  # noqa: BLE001 - any failure means: estimate instead
                _cache[key] = None
    return _cache[key]


def method() -> str:
    return TOKENIZER_NAME if _tokenizer() else ESTIMATE_NAME


def count(text: str) -> int:
    tok = _tokenizer()
    if tok is None:
        return math.ceil(len(text) / CHARS_PER_TOKEN)
    return len(tok.encode(text, add_special_tokens=False).ids)


def truncate(text: str, max_tokens: int) -> str:
    """The longest prefix of `text` that counts at most `max_tokens` tokens."""
    if count(text) <= max_tokens:
        return text
    tok = _tokenizer()
    if tok is None:
        return text[: max_tokens * CHARS_PER_TOKEN]
    offsets = tok.encode(text, add_special_tokens=False).offsets
    cut = text[: offsets[max_tokens - 1][1]] if max_tokens > 0 else ""
    while cut and count(cut) > max_tokens:  # re-tokenizing a cut word can differ by a token
        cut = cut[:-1]
    return cut


def check_budget(max_tokens: int | None) -> None:
    if max_tokens is not None and max_tokens < 1:
        raise ValueError("max_tokens must be at least 1")


def budget_hits(hits: list[dict], max_tokens: int | None = None) -> list[dict]:
    """Add `tokens` to query hits; with a budget, keep hits in rank order while their sum fits.

    A first hit larger than the budget is cut to fit and flagged `truncated`.
    """
    check_budget(max_tokens)
    hits = [{**h, "tokens": count(h["text"])} for h in hits]
    if max_tokens is None:
        return hits
    out, used = [], 0
    for h in hits:
        if used + h["tokens"] > max_tokens:
            if not out:
                text = truncate(h["text"], max_tokens)
                out.append({**h, "text": text, "tokens": count(text), "truncated": True})
            break
        out.append(h)
        used += h["tokens"]
    return out


def fit_lines(text: str, max_tokens: int | None = None) -> str:
    """Whole numbered lines ("12: code") within the budget, then a note naming the next start line."""
    check_budget(max_tokens)
    if max_tokens is None or not text:
        return text
    lines = text.split("\n")
    out, used = [], 0
    for i, line in enumerate(lines):
        n = count(line + "\n")
        if used + n > max_tokens:
            if not out:  # one line larger than the budget: return part of it
                out.append(truncate(line, max_tokens))
                i += 1
            m = re.match(r"(\d+):", lines[i]) if i < len(lines) else None
            if m:
                out.append(f"... truncated at max_tokens={max_tokens}: continue with start={m.group(1)}")
            break
        out.append(line)
        used += n
    return "\n".join(out)
