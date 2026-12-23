"""Feature 003 redaction hardening: PEM blocks, new secret shapes, reference values left readable."""

import json

import pytest

from ragpack.redact import redact_text

# Fake secrets are built by concatenation so no secret-shaped literal is committed.
PEM_BEGIN = "-----BEGIN " + "RSA PRIVATE KEY-----"
PEM_END = "-----END " + "RSA PRIVATE KEY-----"
PEM_BODY = ["MIIEow" + "IBAAKCAQEA" * 6, "q1w2e3r4" * 8, "Zm9vYmFy" * 4 + "=="]

SECRETS = [
    ("password: " + "hunter2" * 2, "generic-secret"),
    ("export API_KEY=" + "abcd1234" + "efgh5678", "generic-secret"),
    ("DATABASE_URL = postgres://admin:" + "S3cret" + "Pass@db/app", "url-credentials"),
    ("STRIPE = '" + "sk_" + "live_" + "a1B2" * 6 + "'", "stripe-key"),
    ("restricted: " + "rk_" + "test_" + "Z9y8" * 6, "stripe-key"),
    ("maps = '" + "AIza" + "Sy" + "A1b2C3d4E5" * 3 + "x_-" + "'", "google-api-key"),
    ("auth = " + "eyJ" + "hbGciOiJIUzI1NiJ9" + "." + "eyJ" + "zdWIiOiIxMjM0In0" + "." + "abcDEF123_-xyz",
     "jwt"),
    ("//registry.npmjs.org/:_authToken " + "npm_" + "A1b2C3" * 6, "npm-token"),
    ("conn = DefaultEndpointsProtocol=https;AccountName=x;" + "Account" + "Key=" + "Ab1+" * 22,
     "azure-storage-key"),
]

S = "hunter2" + "Xq9Zr7"
SECRETS += [
    ("DB_PASS=" + S, "generic-secret"),
    ('password = "correct horse ' + 'battery staple"', "generic-secret"),
    ("DB_PASSWORD=P@ss(w0rd" + "Q9z!", "generic-secret"),
    ("password: %" + "Kx9mQ2zLp", "generic-secret"),
    ('x = "\\"password\\": \\"' + S + '\\""', "generic-secret"),
    ("REDIS_URL=redis://:" + S + "@cache:6379/0", "url-credentials"),
    ("POSTGRES://admin:" + S + "@db/x", "url-credentials"),
    ("ENV DB_PASSWORD " + S, "secret-flag"),
    ("run --password " + S, "secret-flag"),
    ("<password>" + S + "</password>", "xml-secret"),
    ("GH=" + "github_pat_" + "11ABCDEFG" + "a1b2c3d4e5" * 5, "github-token"),
    ("client-key-data: " + "LS0tLS1CRUdJTi" + "BSU0EgUFJJVkFURSBLRVkt", "encoded-private-key"),
    ('"auth": "' + "dXNlcjpwYXNz" + 'd29yZA=="', "docker-auth"),
    ("conn=" + "account" + "key=" + "Ab1+" * 12, "azure-storage-key"),
    ("url = https://x.blob.core.windows.net/c?sv=2020&" + "sig=" + "AbCd1234" * 4, "azure-storage-key"),
    ("SENDGRID = " + "SG." + "a1B2c3D4e5F6g7H8i9J0k1" + "." + "Z" * 43, "sendgrid-key"),
]

REFERENCES = [
    'password = os.environ["DB_PASSWORD"]',
    "token: ${TOKEN}",
    'api_key = os.getenv("KEY")',
    "secret: {{ vault_secret }}",
    "const key = process.env.API_KEY",
    "password: $DB_PASS",
    "token_count = compute_tokens(text)",
    "password: none",
    "token: TODO",
    "clone https://user@host/path",
    "api_key: Optional[str] = None",
    "token = self.session_token",
    'token = request.headers["Authorization"]',
    "secret_name = settings.SECRET_NAME",
    "bypass = something_long",
    "ENV DB_PASSWORD $DB_PASSWORD",
    "max_tokens=16000000",
    "SECRET_KEY: required for production sessions [src/settings.py:3-4]",
    "- Password: optional",
    "    tokens: capacity,",
]


def test_pem_block_redacted_line_by_line():
    lines = ["import os", "KEY = '''", PEM_BEGIN, *PEM_BODY, PEM_END, "'''", "print(KEY)"]
    text, hits = redact_text("\n".join(lines) + "\n")
    out = text.splitlines()
    assert out[:2] == lines[:2] and out[-2:] == lines[-2:]
    assert out[2:-2] == ["[REDACTED:private-key]"] * (len(PEM_BODY) + 2)
    assert [h["line"] for h in hits] == list(range(3, 3 + len(PEM_BODY) + 2))
    assert all(h["type"] == "private-key" for h in hits)


def test_pem_block_without_end_stops_at_first_non_key_line():
    text, hits = redact_text("\n".join(["head", PEM_BEGIN, *PEM_BODY, "tail = 1"]))
    assert text.splitlines() == ["head"] + ["[REDACTED:private-key]"] * (len(PEM_BODY) + 1) + ["tail = 1"]
    assert len(hits) == len(PEM_BODY) + 1 and not text.endswith("\n")


def test_pem_header_mentioned_in_code_keeps_following_lines():
    text, _ = redact_text(f'if line.startswith("{PEM_BEGIN}"):\n    return True\nprint("done")\n')
    assert text.splitlines()[1:] == ["    return True", 'print("done")']


def test_pgp_private_key_block():
    begin, end = "-----BEGIN PGP " + "PRIVATE KEY BLOCK-----", "-----END PGP " + "PRIVATE KEY BLOCK-----"
    text, hits = redact_text("\n".join([begin, "", "lQOYBF" + "xyzSECRETBODY" * 3, "=abcd", end, "after"]))
    assert text.splitlines()[-1] == "after" and len(hits) == 5


@pytest.mark.parametrize(("line", "kind"), SECRETS)
def test_new_secret_shapes_redacted(line, kind):
    text, hits = redact_text(f"before\n{line}\nafter\n")
    assert text == f"before\n[REDACTED:{kind}]\nafter\n"
    assert hits == [{"line": 2, "type": kind}]


@pytest.mark.parametrize("line", REFERENCES)
def test_reference_values_not_redacted(line):
    text = f"before\n{line}\nafter\n"
    assert redact_text(text) == (text, [])


def test_extra_lines_and_hits_per_line():
    text = "a = 1\nb = 2\npassword = '" + "hunter2" * 2 + "'\nc = 3\n"
    redacted, hits = redact_text(text, {2, 4})
    assert redacted == ("a = 1\n[REDACTED:scanner-flagged]\n[REDACTED:generic-secret]\n"
                        "[REDACTED:scanner-flagged]\n")
    assert hits == [{"line": 2, "type": "scanner-flagged"}, {"line": 3, "type": "generic-secret"},
                    {"line": 4, "type": "scanner-flagged"}]


def test_line_numbers_split_on_newline_only():
    text = "# header\x0c\nx = 1\nflagged = value\ny = 2\n"
    redacted, hits = redact_text(text, {3})
    assert redacted.split("\n")[2] == "[REDACTED:scanner-flagged]" and hits == [{"line": 3, "type": "scanner-flagged"}]


def test_redact_value_sees_through_json_escaping():
    from ragpack import mcp_server
    out = mcp_server._out({"summary": 'password = "' + S + '"', "items": ["token: " + S]})
    assert S not in out


def test_summary_chunks_and_patch_never_carry_a_commented_secret(sample_repo):
    import subprocess

    from ragpack import index, writeback
    from ragpack import pack as pk
    from ragpack.paths import pack_dir_for
    (sample_repo / "src/app/settings.py").write_text(f'# admin password = "{S}"\nDEBUG = True\n', encoding="utf-8")
    subprocess.run(["git", "-C", str(sample_repo), "add", "-A"], check=True, capture_output=True)
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    assert S not in (pack / "codemap.json").read_text(encoding="utf-8")
    assert S not in (pack / "chunks.jsonl").read_text(encoding="utf-8")
    assert S not in json.dumps(index.query(pack, "admin password settings", 10))
    patch = writeback.write_back(pack, sample_repo)["patch_path"]
    assert S not in open(patch, encoding="utf-8").read()


def test_semgrep_secret_rules_drive_redaction(monkeypatch, tmp_path):
    from ragpack import security
    result = {"results": [{"check_id": "generic.secrets.security.detected-sendgrid-api-key", "path": "a.py",
                           "start": {"line": 2}, "end": {"line": 3}, "extra": {"severity": "ERROR"}},
                          {"check_id": "python.lang.security.audit.eval-detected", "path": "a.py",
                           "start": {"line": 9}, "extra": {"severity": "WARNING"}}]}
    monkeypatch.setattr(security, "_run", lambda *a, **k: result)
    monkeypatch.setattr(security, "assets_dir", lambda: tmp_path)
    (tmp_path / "semgrep-rules").mkdir()
    found = security.run_semgrep("semgrep", tmp_path, 10)
    assert [f["type"] for f in found] == ["secret", "code"] and found[0]["end_line"] == 3
