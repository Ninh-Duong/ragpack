"""ragpack.toml: repository owners steer what ragpack writes. Problems are warnings, never fatal.

Keys: focus, instructions, language (a tag such as "en" or "vi") and [[pages]] tables (id, title, brief).
The parsed, redacted result is stored in the pack as steering.json, so briefs and the own model read
the same snapshot.
"""

import re
import tomllib
from pathlib import Path

from ragpack import jsonio
from ragpack.redact import redact_text, scrub_paths

FILE = "ragpack.toml"
MAX_TEXT = 2000
MAX_PAGES = 10
LANGUAGE = re.compile(r"^[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
PAGE_KEYS = ("id", "title", "brief")


def _clean(text: str, repo) -> str:
    return redact_text(scrub_paths(text, repo))[0].strip()


def _text(value, key: str, repo, warnings: list[str]) -> str | None:
    if not isinstance(value, str) or not value.strip():
        warnings.append(f"{key}: expected a non-empty string")
        return None
    if len(value) > MAX_TEXT:
        warnings.append(f"{key}: cut to {MAX_TEXT} characters")
        value = value[:MAX_TEXT]
    return _clean(value, repo)


def _page(i: int, page, repo, warnings: list[str]) -> dict | None:
    if not isinstance(page, dict):
        warnings.append(f"pages[{i}]: expected a table with id, title and brief")
        return None
    warnings += [f"pages[{i}]: unknown key {k!r}" for k in page if k not in PAGE_KEYS]
    texts = {k: _text(page.get(k), f"pages[{i}].{k}", repo, warnings) for k in PAGE_KEYS}
    if None in texts.values():
        return None
    texts["id"] = re.sub(r"[^a-z0-9]+", "-", texts["id"].lower()).strip("-")
    return texts


def _pages(value, repo, warnings: list[str]) -> list[dict]:
    if not isinstance(value, list):
        warnings.append("pages: expected [[pages]] tables")
        return []
    out = []
    for i, raw in enumerate(value):
        page = _page(i, raw, repo, warnings)
        if page is None:
            continue
        if not page["id"] or page["id"] in {p["id"] for p in out}:
            warnings.append(f"pages[{i}].id: empty after cleaning, or a duplicate")
        elif len(out) == MAX_PAGES:
            warnings.append(f"pages: only the first {MAX_PAGES} are used")
            break
        else:
            out.append(page)
    return out


def _parse(data: dict, repo, warnings: list[str]) -> dict:
    config = {}
    for key, value in data.items():
        if key in ("focus", "instructions"):
            if (text := _text(value, key, repo, warnings)) is not None:
                config[key] = text
        elif key == "language":
            if isinstance(value, str) and LANGUAGE.match(value):
                config["language"] = value
            else:
                warnings.append("language: expected a language tag such as 'en' or 'vi'")
        elif key == "pages":
            if pages := _pages(value, repo, warnings):
                config["pages"] = pages
        else:
            warnings.append(f"unknown key {key!r}")
    return config


def load(repo: Path) -> tuple[dict, list[str]]:
    """Return (config, warnings). A missing file is an empty config without warnings."""
    path = Path(repo) / FILE
    if not path.is_file():
        return {}, []
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        return {}, [_clean(f"{FILE} is not valid TOML and was ignored: {e}", repo)]
    warnings: list[str] = []
    config = _parse(data, repo, warnings)
    return config, [_clean(w, repo) for w in warnings]


def snapshot(repo: Path, pack: Path) -> dict:
    """Store the steering in the pack; without configuration and warnings there is no steering.json."""
    config, warnings = load(repo)
    data = {"config": config, "warnings": warnings}
    if config or warnings:
        jsonio.write_json(pack / "steering.json", data, indent=1)
    else:
        (Path(pack) / "steering.json").unlink(missing_ok=True)
    return data


def _read(pack: Path) -> dict:
    return jsonio.read_json(Path(pack) / "steering.json", {}) or {}


def config(pack: Path) -> dict:
    return _read(pack).get("config", {})


def warnings(pack: Path) -> list[str]:
    return _read(pack).get("warnings", [])


def language(pack: Path) -> str:
    return config(pack).get("language", "en")


def page_ids(pack: Path) -> list[str]:
    return [f"pages/{p['id']}" for p in config(pack).get("pages", [])]


def page_brief(pack: Path, doc_id: str) -> str | None:
    page = next((p for p in config(pack).get("pages", []) if f"pages/{p['id']}" == doc_id), None)
    return f"{page['title']}: {page['brief']}" if page else None


def suffix(pack: Path) -> str:
    """Steering appended to every brief: focus, owner instructions and output language."""
    cfg = config(pack)
    parts = []
    if cfg.get("focus"):
        parts.append(f"Repository focus (from {FILE}): {cfg['focus']}")
    if cfg.get("instructions"):
        parts.append(f"Owner instructions (from {FILE}): {cfg['instructions']}")
    if cfg.get("language", "en") != "en":
        parts.append(f"Write the document in language '{cfg['language']}'; keep citations unchanged.")
    return "".join(f" {p}" for p in parts)


def steered_brief(pack: Path, doc_id: str, base) -> str:
    """The brief of `doc_id`: an extra page's own brief, else `base()`, plus the steering suffix."""
    return (page_brief(pack, doc_id) or base()) + suffix(pack)
