"""Feature 015: review comments from GitHub and Bitbucket Cloud, against a local server."""

import json
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

from ragpack import reviews
from ragpack.reviews import ReviewError

TOKEN = "made-up-value"
GITHUB = {"kind": "github", "owner": "example", "name": "demo"}
BITBUCKET = {"kind": "bitbucket", "owner": "example", "name": "demo"}


class Server:
    """`routes`: path -> function of the query that returns (status, headers, JSON value or bytes)."""

    def __init__(self) -> None:
        self.routes, self.seen, outer = {}, [], self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                url = urlsplit(self.path)
                outer.seen.append((url.path, parse_qs(url.query), dict(self.headers)))
                route = outer.routes.get(url.path, lambda q: (404, {}, {"message": "secret body"}))
                status, headers, body = route(parse_qs(url.query))
                body = body if isinstance(body, bytes) else json.dumps(body).encode()
                try:
                    self.send_response(status)
                    for name, value in {**headers, "Content-Length": str(len(body))}.items():
                        self.send_header(name, value)
                    self.end_headers()
                    self.wfile.write(body)
                except OSError:
                    pass  # the client gave up, as it should

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def server(monkeypatch):
    s = Server()
    monkeypatch.setattr(reviews, "API", {"github": s.url, "bitbucket": s.url})
    monkeypatch.setenv("NO_PROXY", "*")
    yield s
    s.http.shutdown()
    s.http.server_close()


# ---------- host ----------

@pytest.mark.parametrize("url, expected", [
    ("https://github.com/example/demo.git", GITHUB), ("https://someone:made-up@github.com/example/demo", GITHUB),
    ("git@github.com:example/demo.git", GITHUB), ("ssh://git@ssh.github.com:443/example/demo.git/", GITHUB),
    ("git@bitbucket.org:example/demo.git", BITBUCKET), ("https://x-token-auth:made-up@bitbucket.org/example/demo.git", BITBUCKET),
    ("https://gitlab.com/example/demo.git", None), ("https://github.com.example.com/example/demo", None),
    ("https://github.com/example", None), ("https://github.com/example/../demo", None), ("https://github.com/a/..", None),
    ("https://[broken/example/demo", None), ("/srv/git/demo.git", None), ("https://github.com/ex%20ample/demo", None)])
def test_host(tmp_path, url, expected):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert reviews.host(tmp_path) is None
    subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", url], check=True)
    assert reviews.host(tmp_path) == expected


# ---------- GitHub ----------

def github_row(number: int, login: str = "ada", **changes) -> dict:
    return {"id": number, "user": {"login": login, "type": "User"}, "path": "src/a.py", "line": 7, "original_line": 5,
            "body": f"text {number}", "pull_request_url": "https://api.example.com/repos/example/demo/pulls/12",
            "created_at": "2026-02-03T03:17:00Z", **changes}


def test_github_pages_filter_and_limit(server):
    path = "/repos/example/demo/pulls/comments"
    pages = {1: [github_row(1), github_row(2, "bob"), github_row(3, body=" "), github_row(4, user=None)],
             2: [github_row(5, "ADA", line=None), github_row(6, user={"login": "ada", "type": "Bot"}), github_row(7)]}

    def route(query):
        page = int(query.get("page", ["1"])[0])
        link = f'<{server.url}{path}?page=1>; rel="prev", <{server.url}{path}?page=2>; rel="next"' if page == 1 else ""
        return 200, {"Link": link} if link else {}, pages[page]

    server.routes[path] = route
    found = reviews.comments(GITHUB, "Ada", TOKEN)
    assert found[0] == {"id": "1", "path": "src/a.py", "line": 7, "text": "text 1", "pr": 12, "date": "2026-02-03"}
    assert [c["id"] for c in found] == ["1", "5", "7"] and found[1]["line"] == 5
    assert server.seen[0][1] == {"sort": ["created"], "direction": ["desc"], "per_page": ["100"]}
    assert all(h["Authorization"] == f"Bearer {TOKEN}" and h["User-Agent"] == "ragpack" for _, _, h in server.seen)
    assert TOKEN not in json.dumps(found) + "".join(p + str(q) for p, q, _ in server.seen)
    server.seen.clear()
    assert len(reviews.comments(GITHUB, "ada", TOKEN, limit=1)) == 1 and len(server.seen) == 1
    assert reviews.comments(GITHUB, "ada", TOKEN, limit=0) == [] and len(server.seen) == 1


def test_requests_are_limited(server, monkeypatch):
    path = "/repos/example/demo/pulls/comments"
    server.routes[path] = lambda q: (200, {"Link": f'<{server.url}{path}>; rel="next"'}, [])
    monkeypatch.setattr(reviews, "MAX_REQUESTS", 3)
    assert reviews.comments(GITHUB, "ada", TOKEN) == [] and len(server.seen) == 3


# ---------- Bitbucket ----------

def bitbucket_row(number: int, **changes) -> dict:
    return {"id": number, "user": {"type": "user", "account_id": "1:ada", "uuid": "{u-ada}", "nickname": "Ada"}, "deleted": False,
            "content": {"raw": f"text {number}"}, "inline": {"path": "a.py", "to": None, "from": 4},
            "created_on": "2026-02-03T03:17:00+00:00", **changes}


def test_bitbucket_pages_and_filter(server):
    base = "/repositories/example/demo/pullrequests"
    server.routes[base] = lambda q: (200, {}, {"values": [{"id": 3}]} if "page" in q else
                                     {"values": [{"id": 9, "comment_count": 2}, {"id": 8, "comment_count": 0}],
                                      "next": f"{server.url}{base}?page=2"})
    other = {"type": "user", "account_id": "1:bob", "uuid": "{u-bob}", "nickname": "Bob"}
    server.routes[f"{base}/9/comments"] = lambda q: (200, {}, {"values": [
        bitbucket_row(1), bitbucket_row(2, inline=None), bitbucket_row(3, deleted=True), bitbucket_row(4, user=other)]})
    server.routes[f"{base}/3/comments"] = lambda q: (200, {}, {"values": [bitbucket_row(5, inline={"path": "b.py", "to": 6})]})
    for login in ("1:ada", "{U-ADA}", "ada"):
        server.seen.clear()
        found = reviews.comments(BITBUCKET, login, TOKEN)
        assert [(c["id"], c["path"], c["line"], c["pr"], c["date"]) for c in found] == [
            ("1", "a.py", 4, 9, "2026-02-03"), ("5", "b.py", 6, 3, "2026-02-03")]
    assert f"{base}/8/comments" not in [p for p, _, _ in server.seen]
    assert server.seen[0][1]["state"] == ["OPEN", "MERGED", "DECLINED", "SUPERSEDED"]
    server.routes[f"{base}/3/comments"] = lambda q: (200, {}, {"values": [bitbucket_row(6, user={**other, "nickname": "Ada"})]})
    with pytest.raises(ReviewError, match="Several Bitbucket accounts"):
        reviews.comments(BITBUCKET, "ada", TOKEN)


# ---------- account and errors ----------

def test_author_of_a_commit(server):
    server.routes["/repos/example/demo/commits/abc"] = lambda q: (200, {}, {"author": {"login": "ada"}})
    server.routes["/repositories/example/demo/commit/abc"] = lambda q: (200, {}, {"author": {"user": {"account_id": "1:ada"}}})
    assert reviews.author(GITHUB, "abc", TOKEN + "\n") == "ada" and reviews.author(BITBUCKET, "abc", TOKEN) == "1:ada"
    server.routes["/repos/example/demo/commits/abc"] = lambda q: (200, {}, {"author": None})
    assert reviews.author(GITHUB, "abc", TOKEN) is None and reviews.author(GITHUB, None, TOKEN) is None


@pytest.mark.parametrize("host", [GITHUB, BITBUCKET])
@pytest.mark.parametrize("status, headers, message", [
    (401, {}, "did not accept the token"), (403, {}, "needs read access"), (404, {}, "does not show this repository"),
    (429, {}, "request limit"), (403, {"X-RateLimit-Remaining": "0"}, "request limit"), (500, {}, "HTTP 500")])
def test_errors_are_fixed_texts(server, host, status, headers, message):
    for path in ("/repos/example/demo/pulls/comments", "/repositories/example/demo/pullrequests"):
        server.routes[path] = lambda q: (status, headers, {"message": f"private {TOKEN}"})
    with pytest.raises(ReviewError, match=message) as e:
        reviews.comments(host, "ada", TOKEN)
    assert TOKEN not in str(e.value) and "private" not in str(e.value)


@pytest.mark.parametrize("body", [b"<html>", b"{}", b'"text"', b"[" * 100_000])
def test_unreadable_answers(server, body):
    for path in ("/repos/example/demo/pulls/comments", "/repositories/example/demo/pullrequests"):
        server.routes[path] = lambda q: (200, {}, body)
    for host in (GITHUB, BITBUCKET):
        with pytest.raises(ReviewError, match="could not be read"):
            reviews.comments(host, "ada", TOKEN)


def test_token_never_goes_to_another_host(server):
    other = Server()
    try:
        path, base = "/repos/example/demo/pulls/comments", "/repositories/example/demo/pullrequests"
        server.routes[path] = lambda q: (200, {"Link": f'<{other.url}{path}>; rel="next"'}, [])
        server.routes[base] = lambda q: (200, {}, {"values": [], "next": f"{other.url}{base}"})
        for host in (GITHUB, BITBUCKET):
            with pytest.raises(ReviewError, match="another host"):
                reviews.comments(host, "ada", TOKEN)
        server.routes[path] = lambda q: (302, {"Location": f"{other.url}{path}"}, [])
        with pytest.raises(ReviewError, match="another host"):
            reviews.comments(GITHUB, "ada", TOKEN)
        assert other.seen == []
    finally:
        other.http.shutdown()
        other.http.server_close()


def test_redirect_on_the_same_host_is_followed(server):
    server.routes["/repos/example/demo/pulls/comments"] = lambda q: (301, {"Location": f"{server.url}/moved"}, [])
    server.routes["/moved"] = lambda q: (200, {}, [github_row(1)])
    assert len(reviews.comments(GITHUB, "ada", TOKEN)) == 1


def test_hanging_large_and_unreachable_server(server, monkeypatch):
    path = "/repos/example/demo/pulls/comments"
    monkeypatch.setattr(reviews, "TIMEOUT", 0.3)
    server.routes[path] = lambda q: (time.sleep(1.5), (200, {}, []))[1]
    start = time.monotonic()
    with pytest.raises(ReviewError, match="in time"):
        reviews.comments(GITHUB, "ada", TOKEN)
    assert time.monotonic() - start < 1.4
    monkeypatch.setattr(reviews, "TIMEOUT", 5)
    monkeypatch.setattr(reviews, "MAX_BYTES", 100)
    server.routes[path] = lambda q: (200, {}, b" " * 1000)
    with pytest.raises(ReviewError, match="too large"):
        reviews.comments(GITHUB, "ada", TOKEN)
    monkeypatch.setattr(reviews, "MAX_BYTES", 10_000)
    monkeypatch.setattr(reviews, "TOTAL_LIMIT", -1)
    with pytest.raises(ReviewError, match="in time"):
        reviews.comments(GITHUB, "ada", TOKEN)
    monkeypatch.setattr(reviews, "API", {"github": "http://127.0.0.1:9"})
    with pytest.raises(ReviewError, match="could not be reached|in time"):
        reviews.comments(GITHUB, "ada", TOKEN)


@pytest.mark.parametrize("token", ["", " ", "made up", "made\nup", "m\u00e4de"])
def test_bad_token_is_not_sent_or_shown(server, token):
    with pytest.raises(ReviewError) as e:
        reviews.author(GITHUB, "0123abc", token)
    assert server.seen == [] and (not token.strip() or token not in str(e.value))
    with pytest.raises(ReviewError, match="account name"):
        reviews.comments(GITHUB, " ", TOKEN)
