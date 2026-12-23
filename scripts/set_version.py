"""Set the release version in every place that carries it. The version is chosen by a person.

Usage: uv run python scripts/set_version.py 0.2.0
"""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEMVER = re.compile(r"^\d+\.\d+\.\d+(-[0-9A-Za-z.]+)?$")
# (file, pattern whose group 1 is the version); the first match in each file is the release version
FILES = [
    ("pyproject.toml", r'(?m)^version = "([^"]+)"'),
    ("src/ragpack/__init__.py", r'__version__ = "([^"]+)"'),
    ("app/src-tauri/Cargo.toml", r'(?m)^version = "([^"]+)"'),
    ("app/package.json", r'"version"\s*:\s*"([^"]+)"'),
    ("app/src-tauri/tauri.conf.json", r'"version"\s*:\s*"([^"]+)"'),
]


def current() -> dict[str, str]:
    return {name: re.search(pattern, (ROOT / name).read_text(encoding="utf-8")).group(1) for name, pattern in FILES}


def set_version(version: str) -> None:
    if not SEMVER.match(version):
        raise SystemExit(f"not a semantic version: {version}")
    for name, pattern in FILES:
        path = ROOT / name
        text = path.read_text(encoding="utf-8")
        m = re.search(pattern, text)
        path.write_text(text[:m.start(1)] + version + text[m.end(1):], encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(json.dumps(current(), indent=1))
        raise SystemExit("usage: set_version.py X.Y.Z   (prints the current versions above)")
    set_version(sys.argv[1])
    print(json.dumps(current(), indent=1))
