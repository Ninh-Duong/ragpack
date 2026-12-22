import importlib.util
from pathlib import Path

import ragpack

ROOT = Path(__file__).resolve().parents[1]


def test_all_versions_match():
    spec = importlib.util.spec_from_file_location("set_version", ROOT / "scripts" / "set_version.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    versions = mod.current()
    assert set(versions.values()) == {ragpack.__version__}, versions
