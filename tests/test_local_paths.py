"""No absolute local path may reach a pack, a write-back patch, or this repository's tracked files."""

import subprocess
from pathlib import Path

from ragpack import pack as pk
from ragpack import security, writeback
from ragpack.paths import pack_dir_for
from ragpack.redact import ABS_PATH, scrub_paths

WIN = "\\".join(["C:", "Users", "someone", "proj", "file.py"])  # built at run time: no literal local path here
UNIX = "/" + "home/someone/proj/file.py"


def test_scrub_paths():
    assert scrub_paths(f"failed at {WIN} and {UNIX}") == "failed at <local-path> and <local-path>"
    assert scrub_paths("see https://example.com/home/page and src/a.py") == "see https://example.com/home/page and src/a.py"
    sep = "\\"
    repo = Path(sep.join(["C:", "work", "demo"]))
    assert scrub_paths(sep.join([str(repo), "src", "a.py"]) + " broke", repo) == "./src" + sep + "a.py broke"


def test_scrub_user_names_with_spaces_and_unix_forms_of_windows_paths():
    users, u = "Users", "/" + "Users"
    for path in ("\\".join(["C:", users, "Jane Doe", "proj", "a.txt"]), "\\".join(["C:", users, "jane doe", "a.txt"]),
                 "\\\\".join(["C:", users, "Jane Doe", "a.txt"]), "C:" + u + "/Jane Doe/a", u + "/Jane Doe/a.py",
                 "/mnt" + "/c" + u + "/jane/x", "/c" + u + "/jane/z"):
        assert scrub_paths(f"see {path} now") == "see <local-path> now"
    for path, rest in (("\\".join(["C:", users, "jane"]), " and src\\app"), (u + "/jane", " or src/app"),
                       (u + "/jane", " See docs/readme"), ("\\".join(["C:", users, "jane", "a"]), " Then src\\x")):
        assert scrub_paths(path + rest) == "<local-path>" + rest
    assert scrub_paths("a/c" + u + "/x and https://example.com/c" + u) == "a/c" + u + "/x and https://example.com/c" + u


def test_pack_and_patch_have_no_local_paths(sample_repo, monkeypatch):
    def fake_scan(repo, checks, timeout, ignored=(), progress=None):
        finding = {"tool": "semgrep", "type": "code", "severity": "low", "path": "src/app/util.py", "line": 1,
                   "rule": "r", "message": f"in {repo / 'src' / 'app' / 'util.py'}", "fix": "x"}
        return [finding], [{"check": "osv-scanner", "reason": f"failed: cannot read {repo}\\requirements.txt or {WIN}"}]

    monkeypatch.setattr(security, "scan", fake_scan)
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    pk.write_doc(pack, "ops", "Run", f"Run it from {sample_repo} with make run [Makefile:4-5]. Logs go to {UNIX}.")
    patch = Path(writeback.write_back(pack, sample_repo)["patch_path"]).read_text(encoding="utf-8")
    home = str(Path.home())
    for text in [patch] + [p.read_text(encoding="utf-8", errors="ignore") for p in pack.rglob("*")
                           if p.is_file() and p.name not in ("repo_path.json", "vectors.npy")]:
        assert str(sample_repo) not in text and home not in text
        assert not ABS_PATH.search(text), ABS_PATH.search(text).group(0)


def test_repository_files_have_no_local_paths():
    root = Path(__file__).resolve().parents[1]
    listed = subprocess.run(["git", "-C", str(root), "ls-files", "-co", "--exclude-standard"],
                            capture_output=True, text=True, check=True).stdout.splitlines()
    home, user = str(Path.home()), Path.home().name
    bad = []
    for name in listed:
        path = root / name
        if name.startswith(".specify/") or not path.is_file() or path.stat().st_size > 2_000_000:
            continue  # .specify/ is vendored Spec Kit tooling
        raw = path.read_bytes()
        if b"\0" in raw[:8192]:
            continue  # binary (icons): random bytes can look like paths
        text = raw.decode("utf-8", errors="ignore")
        if home in text or f"\\{user}\\" in text or f"/{user}/" in text or ABS_PATH.search(text):
            bad.append(name)
    assert bad == [], f"absolute local paths in: {bad}"
