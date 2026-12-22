import pytest

from conftest import FAKE_AWS_KEY
from ragpack import ingest, profiles
from ragpack.redact import redact_text


def test_list_files_excludes_secret_and_ignored(sample_repo):
    files, skipped = ingest.list_files(sample_repo, profiles.get("standard"))
    assert "src/app/main.py" in files
    assert ".env" not in files and "build/out.txt" not in files
    assert {"path": ".env", "reason": "secret file"} in skipped


def test_profile_limit_recorded(sample_repo):
    files, skipped = ingest.list_files(sample_repo, {**profiles.get("quick"), "max_files": 2})
    assert len(files) == 2
    assert any(s["reason"] == "profile file limit" for s in skipped)


def test_non_git_folder_raises(tmp_path):
    with pytest.raises(ValueError):
        ingest.revision(tmp_path)


def test_unknown_profile_raises():
    with pytest.raises(ValueError):
        profiles.get("huge")


@pytest.mark.parametrize("line", [
    f"key = '{FAKE_AWS_KEY}'",
    "-----BEGIN RSA PRIVATE KEY-----",
    "token: 'ghp_" + "a" * 36 + "'",
    "password = 'hunter2hunter2'",
    "ANTHROPIC='sk-ant-" + "x" * 30 + "'",
])
def test_secret_lines_redacted(line):
    text, hits = redact_text(f"before\n{line}\nafter\n")
    assert line not in text and "[REDACTED:" in text and len(hits) == 1
    assert text.startswith("before\n") and text.endswith("after\n")


def test_clean_text_unchanged_and_extra_lines():
    text = "a = 1\nb = 2\n"
    assert redact_text(text) == (text, [])
    redacted, hits = redact_text(text, {2})
    assert redacted == "a = 1\n[REDACTED:scanner-flagged]\n" and hits[0]["line"] == 2
