"""Feature 003 redaction hardening: PEM blocks, new secret shapes, reference values left readable."""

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
]


def test_pem_block_redacted_line_by_line():
    lines = ["import os", "KEY = '''", PEM_BEGIN, *PEM_BODY, PEM_END, "'''", "print(KEY)"]
    text, hits = redact_text("\n".join(lines) + "\n")
    out = text.splitlines()
    assert out[:2] == lines[:2] and out[-2:] == lines[-2:]
    assert out[2:-2] == ["[REDACTED:private-key]"] * (len(PEM_BODY) + 2)
    assert [h["line"] for h in hits] == list(range(3, 3 + len(PEM_BODY) + 2))
    assert all(h["type"] == "private-key" for h in hits)


def test_pem_block_without_end_redacts_to_end_of_text():
    text, hits = redact_text("\n".join(["head", PEM_BEGIN, *PEM_BODY, "tail"]))
    assert text.splitlines() == ["head"] + ["[REDACTED:private-key]"] * (len(PEM_BODY) + 2)
    assert len(hits) == len(PEM_BODY) + 2 and not text.endswith("\n")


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
