"""Feature 010: values that cannot be secrets are cleared, everything doubtful is still hidden."""

import random
import string
import subprocess
import time

import pytest
from conftest import FAKE_AWS_KEY
from test_redact_hardening import REFERENCES, SECRETS

from ragpack import exports, freshness, redact, security
from ragpack import pack as pk
from ragpack.paths import pack_dir_for
from ragpack.redact import find_secret, redact_text, redact_value

# Fake secrets are built by concatenation so no secret-shaped literal is committed.
R = "hunter2" + "Xq9Zr7"  # looks random
W = "sun" + "shine"  # a word somebody chose
PW, TK, KEY = "pass" + "word", "tok" + "en", "api" + "_key"

CLEARED = {
    "quoted placeholder": [
        f'"{KEY}": "<SET_BY_USER>"', f'{PW} = "${{DB_PASSWORD}}"', f'{PW}: "{{{{ vault_value }}}}"', f'{PW}: "********"',
        f'{TK}: "$DEPLOY_TOKEN"', f'{TK}: "$(cat /run/value)"', f'x = "{{\\"{KEY}\\": \\"<SET_BY_USER>\\"}}"',
        f'{TK}: "${{{{ secrets.DEPLOY }}}}"', f"{PW}='xxxxxxxxxxxx'"],
    "bare placeholder": [
        f"{TK}: <your {TK} here>", f"{PW}: <your-{PW}>", f"{TK.upper()}=$(openssl rand -hex 16)", f"{PW}=xxxxxxxxxx",
        f"{TK}: $DEPLOY_TOKEN", f"{TK}: ${{{{secrets.DEPLOY}}}}", f"{PW}: ${{DB_PASSWORD}}", f"{PW}: ${{DB_PASSWORD:-}}"],
    "flag, XML and URL placeholders": [
        f"run --{TK} <your-{TK}>", f"run --{TK}=<your-{TK}> --verbose", f"run --{PW} '<your-{PW}>'",
        f"run --{PW} xxxxxxxx", f"ENV DB_PASSWORD=<your-{PW}>", f"<{PW}>xxxxxxxx</{PW}>",
        f"<{PW}>{{{{ db_value }}}}</{PW}>", "postgres://admin:${DB_PASSWORD}@db/app", "https://user:****@host",
        "https://<user>:<pass>@host", "https://x-access-token:$(get-it)@host",
        "https://x-access-token:${DEPLOY_TOKEN}@host/a.git"],
    "example URL": ["https://user:pass@host", "see `https://username:" + PW + "@host/path`.",
                    "https://user:pass@a and https://user:pass@b"],
    "token counts": ["max_tokens=max_output_tokens,", "max_tokens=limit*2+used", "max_tokens: 100000)"],
    "a variable passed on": [
        "admin_token=admin_token,", "self.admin_token = admin_token", "this.accessToken = accessToken;",
        "Anthropic(api_key=api_key)", "tokens: (service_config.token,", r"confirm_token: (\S+?)\.?$",
        f"connect({PW}=db_{PW})", f"connect(user='x', {PW}=dbPassword, port=1)", f"open(f(key), {PW}=config.db_{PW})"],
    "type names": [f"{TK}: ActivityCall,", f"def run({TK}: ActivityCall) -> None:", f"{TK}: ActivityCall = None"],
    "text for people": [
        '"credentialsRequired": "Credentials required"', '"credentialsRequired": "Vui lòng nhập thông tin đăng nhập"',
        '"tokenExpired": "Your session has expired. Sign in again."', f'"{TK}": "your_dev_{TK}"',
        f'"{KEY}": "YOUR-SERVICE-KEY"', f'"{KEY}": "insert_{TK}_here"'],
    "backticks": [f"{PW}: `organization`,", f"{PW}: `settings.value`.", f"{TK}: `<your-{TK}>`"],
    "credentials": ['"mcps.credentials": "Needs credentials in its private config."', "f(credentials=credentials)"],
    "end of a statement": [f"{TK} = config.{TK};", f"{TK} = read({TK});"],
}

HEX, HEADER = "9f8e7d6c" + "5b4a3f2e", "kdofah" + "geiwoqpalsk"
REVIEW = [  # found by the reviewers of feature 010
    f'API_KEY="<API_KEY>"  # prod: {HEX}', f'{KEY} = "${{API_KEY}}" || "{HEX}"',
    f'{{"{KEY}": "API key for billing", "default": "{HEX}"}}', f'docker login --{PW} "<PASSWORD>" # Summer' + "2024!",
    f"deploy --{TK} <TOKEN> {HEX}", f"https://user:pass@host # {HEX}", f"<{PW}>xxxxxxxx</{PW}> {HEX}",
    f"f(admin_{TK}=admin_{TK}) # {HEX}",
    "ACCESS_KEY=Falcon" + "@123;", "credentials: Welcome" + "@123,", f"{{user: svc, {KEY}: Summer" + "#24, x: 1}",
    "Server=db;AccessKey=V!cb!KLK" + "mQ@oeWk&MAsf;Port=1", f"self.{KEY} = Welcome" + "@123",
    f"access_{TK} = iADgV" + "$F[ihXC",
    "ACCESS_KEY=C]daG" + "){8{DT", "ACCESS_KEY=:PCjUg" + "Rq{SBC",
    f"export ADMIN_TOKEN=master_{TK};", f"Server=db;AccessKey=blue.{KEY};Port=1",
    '"credentials": "Username: admin, Password: ' + 'letmein"', '"credentials": "admin ' + 'letmein"',
    'credentials = "Server=db; User Id=sa; Password=' + 'hunter"', 'credentials: "deploy:falcon ' + 'root:sunset"',
    '"credentials": "purple monkey dish ' + 'washer"', "api_credential: Sunset" + "Falcon,",
    f'{TK}: "{{{{ {HEX} }}}}"', f"{TK}: {{{{{HEX}}}}}", f"<{PW}>{{{{ x | default('Summer" + f"2024') }}}}</{PW}>",
    f'{PW}: "$(base64 -d <<< {HEX}==)"', f'{TK}="$(/bin/echo {W})"', f'{TK}: "{{{{YQxcMar' + 'Lmmgp}}"',
    f'auth_{TK} = "Authorization: Bearer {HEADER}"', 'backup_tokens = "482913 ' + '771204 550192"',
    'backup_tokens = "Recovery codes 482913 ' + '771204"',
]

HIDDEN = [
    f'{PW}="change' + 'me"', 'passphrase = "correct horse ' + 'battery staple"', f'{TK}="Bearer {R}{R}"',
    f'{TK}="Bearer ' + "kdofah" + 'geiwoqpalsk"', f"DB_PASSWORD=my_{PW}", f'{TK}="<TOKEN>{R}"', f'{TK}="<API_TOKEN>" + "{R}"',
    f'{TK}="<API_TOKEN>""{R}"', f'{TK}="<API_TOKEN>"{R}', f'{PW}: MySecret' + 'Pass,', f"{{{PW}: my_{PW}, user: x}}",
    f'ADMIN_TOKEN="my-secret-{TK}"', f"ADMIN_TOKEN=my_admin_{TK}", 'secret="your_real_' + 'secret"',
    f"tokens: {R},{R}", f'{TK}: "a1b2 c3d4 ' + 'e5f6"', "client_secret: Abc" + "DefGhi,",
    "postgres://postgres:" + "postgres@db", f"https://admin:{PW}@host", f"self.{PW} = my_{PW}",
    'gmail_token="abcd efgh ' + 'ijkl mnop"', f'{TK}="' + "QmFzZVNpeHR5Rm" + '91ckRhdGE="',
    f'{KEY}="' + "QkdjWmLpTrXs" + 'NbVcZq"',
    # stricter than the trial
    "ADMIN_TOKEN=Sunshine" + "Monday", f"{TK}: Sunshine" + "Monday",  # a type name needs an annotation
    f"'host=x, {PW}=my_{PW}, port=1'", f"host=x, {PW}=MySecret" + "Pass, port=1",  # connection strings
    f"{{{KEY}: abcd-efgh-" + "ijkl-mnop, x: 1}", f"{{{TK}: my-secret-{TK}, x: 1}}",  # YAML, not code
    "DEPLOY_TOKENS=alpha-" + "bravo", f'{KEY}: "enter-Sandman-' + 'Metal"',
    f'"credentials": "admin / {W}"', *REVIEW, "{credentials: admin:" + "letmein, x: 1}",
    'private_key = "' + "able cage dust " * 4 + '"',  # recovery phrase of a wallet
    f"{PW}: ${{DB_PASSWORD:-{R}}}", f'{PW}: "${{DB_PASSWORD:-{R}}}"',  # the default is the secret
    f'{TK}="$(echo {R}|base64)"', f'{TK}="<{R}>"', f"{PW}: $3cret" + "Horse",
    f'secret/{TK}: "correct horse ' + 'battery"',
    f"https://{R}:xxxx@host", f"https://user:pass@{R}@host",
]

BOTH = [  # a cleared match must not swallow a real secret on the same line
    f'{{"{KEY}": "<SET_BY_USER>", "{PW}": "{R}"}}', f"{TK} = {PW} = '{R}'", f"{TK} = read({PW}='{R}')",
    f"tokens: (config.{TK},{PW}={R}", f"https://user:pass@host https://admin:{R}@host",
    f"run --{TK} <your-{TK}> --{PW} {R}", f"ENV A_TOKEN=<your-{TK}> B_PASSWORD=abc" + "123",
    f"<{PW}>xxxxxxxx</{PW}><{PW}>{R}</{PW}>", f'"credentials": "Use {PW}={R} here please"',
    f'x = "{{\\"{TK}\\": \\"your_dev_{TK}\\", \\"{PW}\\": \\"{R}\\"}}"', f"{TK}: <your-{TK}> # {PW}: {R}",
]


@pytest.mark.parametrize("line", [line for group in CLEARED.values() for line in group])
def test_values_that_cannot_be_secrets_stay_readable(line):
    assert find_secret(line) is None and find_secret(f"12: {line}") is None


@pytest.mark.parametrize("line", [*HIDDEN, *BOTH, *(line for line, _ in SECRETS)])
def test_every_secret_line_is_hidden_with_and_without_a_line_number(line):
    kind = find_secret(line)
    assert kind and find_secret(f"12: {line}") == kind
    assert redact_text(f"a\n{line}\nb\n")[0] == f"a\n[REDACTED:{kind}]\nb\n" and redact_value([line]) == [f"[REDACTED:{kind}]"]


@pytest.mark.parametrize("line", REFERENCES)
def test_references_have_the_same_answer_with_a_line_number(line):
    assert find_secret(f"  12: {line}") is None


FORMS = [f'{KEY} = "%s"', f'"{TK}": "Bearer %s"', f"{TK.upper()}=%s", f"{TK}: %s", f"{{{PW}: %s, x: 1}}", f"f({PW}=%s)",
         f"run --{TK} %s", f"<{PW}>%s</{PW}>", "https://admin:%s@host", f"{TK}: `%s`", f"self.{TK} = %s"]


@pytest.mark.parametrize("form", FORMS)
def test_random_values_are_hidden(form):
    rng = random.Random(10)
    for alphabet in (string.ascii_letters + string.digits, string.hexdigits.lower()[:16]):
        for size in (16, 24, 32, 40):
            for _ in range(250):
                value = "".join(rng.choices(alphabet, k=size))
                if any(c.isdigit() for c in value) and any(c.isalpha() for c in value):
                    assert find_secret(form % value), (form, size)


def test_random_letters_in_the_weakest_position_are_nearly_always_hidden():
    rng = random.Random(10)
    values = ("".join(rng.choices(string.ascii_letters, k=rng.choice((16, 24, 32)))) for _ in range(20000))
    assert sum(find_secret(f"{TK}: {v},") is None for v in values) <= 20  # 0.1%


def _reference_answer(line):
    """The rules without the quick check."""
    for kind, pattern in redact.PATTERNS:
        harmless = redact._HARMLESS.get(kind, lambda line, m: False)
        if redact._found(pattern, harmless, line) if kind in redact._HARMLESS else pattern.search(line):
            return kind
    return "generic-secret" if redact._found(redact._ASSIGN, redact._harmless_assignment, line) else None


def test_quick_check_never_misses_what_a_rule_finds():
    names = ["password", "passwd", "pwd", "passphrase", "secret", "token", "credential", "api_key", "apikey", "access-key",
             "private_key", "client_secret", "pass"]
    lines = [f"{name} = '{R}'" for name in names] + [f"run --{n} {R}" for n in ("password", "passwd", "token", "secret",
                                                                               "api-key")]
    lines += [f"ENV X_{n} {R}" for n in ("PASSWORD", "PASSWD", "SECRET", "TOKEN", "API_KEY", "APIKEY", "PASS")]
    lines += [f"<my{n}>{R}</my{n}>" for n in ("password", "secret", "token", "apikey")]
    lines += ["gh" + c + "_" + "aB3" * 13 for c in "pousr"] + ["xox" + c + "-" + "1a" * 9 for c in "abpr"]
    lines += [k + "k_" + m + "_" + "aB3" * 7 for k in "rs" for m in ("live", "test")]
    lines += ["AK" + "IA" + "Q7RX2M4P9TZW6K3B", "AS" + "IA" + "Q7RX2M4P9TZW6K3B", "sk-" + "aB3" * 8, "sk-" + "ant-" + "aB3" * 8,
              "sk-" + "proj-" + "aB3" * 8, "-----BEGIN " + "PRIVATE KEY-----"]
    lines += [line for line, _ in SECRETS] + HIDDEN + BOTH
    # Characters that Python's case-insensitive search treats as s, k and i.
    lines += [line.translate(table) for line in lines
              for table in (str.maketrans("sS", "\u017f\u017f"), str.maketrans("kK", "\u212a\u212a"),
                            str.maketrans("iI", "\u0131\u0130"), None) if table] + [line.upper() for line in lines]
    found = [line for line in lines if _reference_answer(line)]
    assert len(found) > 200 and [line for line in found if not redact._suspicious(line)] == []
    assert {kind for kind, _ in redact.PATTERNS} <= {_reference_answer(line) for line in lines}


@pytest.mark.parametrize("unit", [
    "t.token=e.token,n.apiKey=r.apiKey,{accessToken:a,tokens:(n,r)=>{},maxTokens:4096},", "token=getToken(a,b,c)+1,",
    "f(t.token),g(max_tokens=max_output_tokens), ", 'token="some words here",', "token_", "a-key-", "PASS"])
def test_a_long_minified_line_is_read_in_bounded_time(unit):
    for prefix in ("", 'api_key="your_', "ENV "):
        start = time.perf_counter()
        find_secret(prefix + unit * (2**20 // len(unit)) + '"')
        assert time.perf_counter() - start < 10  # about one second; the rest is for a busy machine


def test_random_values_with_symbols_are_rarely_cleared():
    rng, symbols = random.Random(10), string.ascii_letters + string.digits + "!@#$%^&*()[]{};:,.?<>=+-_"
    for form in ("ACCESS_KEY=%s", "API_TOKEN=%s;", f"{{{KEY}: %s, x: 1}}", f"self.{KEY} = %s", f'{KEY}="%s"', f"{PW}: %s,"):
        values = ("".join(rng.choices(symbols, k=rng.choice((12, 20)))) for _ in range(3000))
        lines = [form % v for v in values]  # some look like a call or a subscript, which was always readable
        assert sum(find_secret(x) is None and redact.former_kind(x) is not None for x in lines) <= 60, form  # 2%


# ---------- packs written with other rules (format 1.4) ----------

LIMITS, REAL = "src/app/limits.py", f"{PW} = '{R}'"
CODE = ["call(max_tokens=max_output_tokens)", "retries = 3", REAL, "size = 1", "call(admin_token=admin_token)", "end = True"]


def _write(repo, lines):
    (repo / LIMITS).write_text("\n".join(lines) + "\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, capture_output=True)


@pytest.fixture
def old_pack(sample_repo, monkeypatch):
    """A pack of format 1.4, whose rules also hid the two calls, with a document that cites hidden lines."""
    _write(sample_repo, CODE)
    new_rules = redact.find_secret
    with monkeypatch.context() as m:
        m.setattr(pk, "PACK_FORMAT_VERSION", "1.4")
        m.setattr(redact, "find_secret", lambda line: "generic-secret" if "call(" in line else new_rules(line))
        pk.scan(sample_repo, "quick")
        pack = pack_dir_for(sample_repo)
        body = f"The call passes a limit [{LIMITS}:1-2]. A value is set [{LIMITS}:3]. Another call [{LIMITS}:5]."
        assert pk.write_doc(pack, "usage", "Usage", body)["ok"]
    assert pk.load_manifest(pack)["redactions"][LIMITS] == [1, 3, 5]
    return pack


def _usage(pack):
    entry = next(d for d in pk.load_manifest(pack)["documents"] if d["id"] == "usage")
    return entry, pk.read_document(pk.doc_path(pack, "usage"))[0]


def _stale(pack):
    return [r for s in freshness.report(pack)["stale"] if s["doc_id"] == "usage" for r in s["reasons"]]


def test_document_stays_fresh_when_its_lines_are_no_longer_hidden(sample_repo, old_pack):
    before = _usage(old_pack)[0]["anchors"]
    assert _stale(old_pack) == [] and freshness.report(old_pack)["moved_citations"] == []  # before the rescan
    pk.scan(sample_repo, "quick")
    manifest, (entry, meta) = pk.load_manifest(old_pack), _usage(old_pack)
    assert manifest["pack_format_version"] == "1.5" and manifest["redactions"][LIMITS] == [3]
    assert manifest["incremental"]["files_reused"] == 0  # a full scan
    assert entry["status"] == "written" and "stale_citations" not in entry
    assert entry["anchors"] == meta["anchors"] and set(entry["anchors"]) == set(before)
    assert {c for c in before if before[c] != entry["anchors"][c]} == {f"{LIMITS}:1-2", f"{LIMITS}:5"}
    assert _stale(old_pack) == [] and freshness.report(old_pack)["moved_citations"] == []
    pk.scan(sample_repo, "quick")
    assert _usage(old_pack)[0] == entry


def test_document_about_other_content_is_not_made_fresh(sample_repo, old_pack):
    """Written while the file was edited; then the edit was undone, so the file is as scanned but not as cited."""
    _write(sample_repo, [CODE[0], "retries = 4", *CODE[2:]])
    assert pk.write_doc(old_pack, "usage", "Usage", f"Four retries [{LIMITS}:1-2]. Another call [{LIMITS}:5].")["ok"]
    _write(sample_repo, CODE)
    for _ in range(2):
        assert _stale(old_pack) == [f"{LIMITS}:1-2: cited lines changed"]
        pk.scan(sample_repo, "quick")


def test_really_changed_line_still_goes_stale(sample_repo, old_pack):
    _write(sample_repo, ["call(max_tokens=other)", *CODE[1:]])
    assert f"{LIMITS}:1-2: cited lines changed" in _stale(old_pack)
    pk.scan(sample_repo, "quick")
    entry = _usage(old_pack)[0]
    assert entry["status"] == "stale" and f"{LIMITS}:1-2" in entry["stale_citations"]
    pk.scan(sample_repo, "quick")
    assert _usage(old_pack)[0]["status"] == "stale"


def test_anchor_is_never_moved_to_another_hidden_line(sample_repo, old_pack):
    _write(sample_repo, CODE[:4] + ["size = 2", CODE[4], "x = 1", REAL])
    assert freshness.report(old_pack)["moved_citations"] == []
    pk.scan(sample_repo, "quick")
    entry, meta = _usage(old_pack)
    assert set(entry["anchors"]) == set(meta["anchors"]) == {f"{LIMITS}:1-2", f"{LIMITS}:3", f"{LIMITS}:5"}
    assert entry["status"] == "stale" and f"{LIMITS}:5" in entry["stale_citations"]


def test_stale_citation_keeps_its_old_hash(sample_repo, old_pack):
    pk.jsonio.update_json(old_pack / "manifest.json", lambda m: [
        d.update(status="stale", stale_citations=[f"{LIMITS}:5"]) for d in m["documents"] if d["id"] == "usage"] and m)
    before = _usage(old_pack)[0]["anchors"]
    pk.scan(sample_repo, "quick")
    entry = _usage(old_pack)[0]
    assert entry["status"] == "stale" and entry["anchors"][f"{LIMITS}:5"] == before[f"{LIMITS}:5"]


# ---------- findings in test files, SBOM ----------

def test_general_findings_in_test_files_are_low_and_labelled(sample_repo):
    (sample_repo / "tests/test_login.py").write_text(f"{REAL}\nKEY = '{FAKE_AWS_KEY}'\n", encoding="utf-8")
    _write(sample_repo, [REAL])
    pk.scan(sample_repo, "quick")
    pack = pack_dir_for(sample_repo)
    found = {(f["path"], f["line"]): (f["severity"], f.get("test_file")) for f in pk.load_json(pack, "findings.json")}
    assert found[("tests/test_login.py", 1)] == ("low", True) and found[("tests/test_login.py", 2)] == ("high", True)
    assert found[(LIMITS, 1)] == ("high", None)
    text = pk.doc_path(pack, "security").read_text(encoding="utf-8")
    assert "**low** generic-secret (test file): " in text and "**high** aws-access-key (test file): " in text
    assert R not in pk.read_file(pack, "tests/test_login.py") and R not in text


def test_scanner_findings_in_test_files_keep_their_severity():
    found = security.mark_tests([{"tool": "gitleaks", "rule": "generic-secret", "path": "tests/a.py", "severity": "high"},
                                 {"tool": "osv-scanner", "rule": "X-1", "path": "tests/a.go", "severity": "critical"}])
    assert [(f["severity"], f["test_file"]) for f in found] == [("high", True), ("critical", True)]


@pytest.mark.parametrize(("path", "is_test"), [
    ("tests/a.py", True), ("src/__tests__/a.tsx", True), ("pkg/testdata/a.go", True), ("src/test_login.py", True),
    ("pkg/login_test.go", True), ("src/user.spec.ts", True), ("src/user.test.mjs", True),
    ("environments/test/secrets.yaml", False), ("helm/values/test.yaml", False), ("deploy/testnet/config.yaml", False),
    ("src/testimonials/db.py", False), ("config/test-prod.env", False), ("k8s/app.spec.yaml", False), ("src/contest.py", False)])
def test_only_source_files_of_tests_are_test_files(path, is_test):
    f = security.mark_tests([{"tool": "builtin", "rule": "generic-secret", "path": path, "severity": "high"}])[0]
    assert (f["severity"], f.get("test_file", False)) == (("low", True) if is_test else ("high", False))


def test_sbom_asks_for_every_package(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(security, "tool_path", lambda name: name)
    monkeypatch.setattr(security, "_run", lambda cmd, *a, **k: calls.append(cmd) or {"components": [{"name": "six"}]})
    assert exports.sbom(tmp_path, ["osv-scanner"], 10)[0] and "--all-packages" in calls[0]
