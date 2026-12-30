import subprocess
from pathlib import Path

import pytest

# Built by concatenation so no secret-shaped literal is committed.
FAKE_AWS_KEY = "AKIA" + "Q7RX2M4P9TZW6K3B"

FILES = {
    "README.md": "# demo\n\nConverts images to text.\n\nRun with `make run`.\n",
    "src/app/__init__.py": "",
    "src/app/main.py": (
        "import sys\n\n\nclass Converter:\n    def convert(self, path):\n        return path.upper()\n\n\n"
        "def main(argv=None):\n    print(Converter().convert(sys.argv[1]))\n\n\n"
        "if __name__ == '__main__':\n    main()\n"
    ),
    "src/app/util.py": "def helper(x):\n    return x * 2\n",
    "tests/test_main.py": "from app.main import Converter\n\n\ndef test_convert():\n    assert Converter().convert('a') == 'A'\n",
    "Makefile": "install:\n\tpip install -r requirements.txt\n\nrun:\n\tpython -m app.main\n\ntest:\n\tpytest\n",
    "requirements.txt": "requests==2.19.0\n",
    "config.py": f"REGION = 'us-east-1'\nAWS_KEY = '{FAKE_AWS_KEY}'\nDEBUG = True\n",
    ".env": f"AWS_KEY={FAKE_AWS_KEY}\n",
    ".gitignore": "build/\n",
    "build/out.txt": "ignored\n",
}


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def sample_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "demo"
    for name, text in FILES.items():
        (repo / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / name).write_text(text, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "-c", "user.name=test", "-c", "user.email=test@example.invalid",
         "commit", "-q", "-m", "init")
    return repo


@pytest.fixture(autouse=True)
def isolated_home(tmp_path: Path, monkeypatch) -> Path:
    home = tmp_path / "ragpack-home"
    monkeypatch.setenv("RAGPACK_HOME", str(home))
    monkeypatch.setenv("RAGPACK_ASSETS", str(tmp_path / "no-assets"))
    from ragpack import programs
    # No real scanners.
    find, scanners = programs.find, {"gitleaks", "osv-scanner", "semgrep"}
    monkeypatch.setattr(programs, "find", lambda names, folders=(): [] if scanners & set(names) else find(names, folders))
    return home


@pytest.fixture
def python_parser() -> None:
    """Skip a test that needs symbols when the Python tree-sitter parser is not installed."""
    from ragpack import codemap
    if "python" not in codemap._pack()[1]:
        pytest.skip("python parser not installed")
