"""Review comments of one person, read from GitHub or Bitbucket Cloud with the user's own token.

Only GET requests, only to the API host of the repository's `origin`. The token is in the Authorization header
and nowhere else: not in an address, a message or a result. Answers of the host are never repeated in an error.

Checked against the official documentation in December 2026:
- GitHub: GET /repos/{owner}/{repo}/pulls/comments (sort, direction, per_page up to 100, Link header). A fine-grained
  token needs "Pull requests: read". The documentation names no permission for GET /user.
- Bitbucket Cloud: an API token works as Bearer alone, or as Basic with the e-mail address of the account; Bearer
  is used, so no address is needed. Scopes: read:pullrequest:bitbucket, and read:user:bitbucket for GET /user.
Not found in the documentation: that Bitbucket lists at most 50 pull requests a page, that `sort` takes "-updated_on"
for them, and that the hosts report a reached limit as 429 (GitHub also as 403 with X-RateLimit-Remaining: 0).
"""

import json
import re
import subprocess
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from http.client import HTTPException
from pathlib import Path
from urllib.parse import quote, urlsplit

API = {"github": "https://api.github.com", "bitbucket": "https://api.bitbucket.org/2.0"}
NAMES = {"github": "GitHub", "bitbucket": "Bitbucket"}
HOSTS = {"github.com": "github", "www.github.com": "github", "ssh.github.com": "github",
         "bitbucket.org": "bitbucket", "www.bitbucket.org": "bitbucket", "altssh.bitbucket.org": "bitbucket"}
TIMEOUT = 20.0  # seconds without any data
TOTAL_LIMIT = 60.0  # seconds for one response
MAX_BYTES = 20 * 1024**2  # of one response
MAX_REQUESTS = 300  # for one person; Bitbucket needs one for each pull request
SCP_LIKE = re.compile(r"(?:[^@/\s]+@)?([^:/\s]+):(?!//)(.+)")
PART = re.compile(r"[\w.-]+")
NEXT_LINK = re.compile(r'<([^<>]+)>\s*;[^,<]*\brel="?next\b')


class ReviewError(RuntimeError):
    """The comments could not be read; the message is fixed text and safe to show."""


# ---------- which repository ----------

def host(repo: Path) -> dict | None:
    """Where `origin` points, or None when that is not GitHub or Bitbucket Cloud. Credentials in it are dropped."""
    r = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "origin"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return _parse(r.stdout.strip()) if r.returncode == 0 else None


def _parse(url: str) -> dict | None:
    if "://" in url:
        try:
            parts = urlsplit(url)
            server, path = parts.hostname or "", parts.path
        except ValueError:
            return None
    elif m := SCP_LIKE.fullmatch(url):
        server, path = m.groups()
    else:
        return None
    kind, names = HOSTS.get(server.lower()), path.strip("/").removesuffix(".git").split("/")
    if not kind or len(names) != 2 or not all(PART.fullmatch(n) and n.strip(".") for n in names):
        return None
    return {"kind": kind, "owner": names[0], "name": names[1]}


# ---------- requests ----------

def _origin(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    return parts.scheme, parts.netloc


class _SameHost(urllib.request.HTTPRedirectHandler):
    """urllib would send the token on to any host a redirect names."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if _origin(newurl) != _origin(req.full_url):
            raise ReviewError("The server sent ragpack to another host, so the request was stopped.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _raise(kind: str, status: int, headers) -> None:
    name = NAMES[kind]
    if status == 429 or status == 403 and headers.get("X-RateLimit-Remaining") == "0":
        raise ReviewError(f"The request limit of {name} is reached. Try again later.")
    raise ReviewError({
        401: f"{name} did not accept the token. Save a new one.",
        403: f"The token may not read this. It needs read access to pull requests on {name}.",
        404: f"{name} does not show this repository to the token. Check that the token has access to it.",
    }.get(status, f"{name} answered with an error (HTTP {status})."))


def _body(response, name: str) -> bytes:
    """Read with a limit on size and time: the socket time limit alone allows an endless trickle."""
    data, deadline = bytearray(), time.monotonic() + TOTAL_LIMIT
    while chunk := response.read1(1 << 16):
        data += chunk
        if len(data) > MAX_BYTES:
            raise ReviewError(f"The answer of {name} is too large.")
        if time.monotonic() > deadline:
            raise ReviewError(f"{name} did not answer in time.")
    return bytes(data)


def _get(kind: str, url: str, token: str) -> tuple[object, str | None]:
    """The JSON of one page and the address of the next page."""
    name, token = NAMES[kind], token.strip()
    if not re.fullmatch(r"[!-~]+", token):  # http.client would repeat a bad header value in its error
        raise ReviewError(f"The token for {name} is empty or holds characters that no token has.")
    headers = {"Authorization": f"Bearer {token}", "Accept": "application/json", "User-Agent": "ragpack"}
    if kind == "github":
        headers |= {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    try:
        with urllib.request.build_opener(_SameHost).open(urllib.request.Request(url, headers=headers),
                                                         timeout=TIMEOUT) as response:
            data, link = json.loads(_body(response, name)), response.headers.get("Link") or ""
    except urllib.error.HTTPError as e:
        with e:
            _raise(kind, e.code, e.headers)
    except TimeoutError:
        raise ReviewError(f"{name} did not answer in time.") from None
    except (OSError, HTTPException) as e:
        late = isinstance(getattr(e, "reason", None), TimeoutError)
        raise ReviewError(f"{name} did not answer in time." if late else f"{name} could not be reached.") from None
    except (ValueError, RecursionError):
        raise ReviewError(f"The answer of {name} could not be read.") from None
    if kind == "github":
        found = NEXT_LINK.search(link)
        return data, found[1] if found else None
    return data, data.get("next") if isinstance(data, dict) else None


class _Reader:
    """Pages of one host, with one limit on requests for all of them."""

    def __init__(self, kind: str, token: str) -> None:
        self.kind, self.token, self.left = kind, token, MAX_REQUESTS

    def rows(self, path: str) -> Iterator[dict]:
        url = API[self.kind] + path
        while url and self.left > 0:
            self.left -= 1
            data, url = _get(self.kind, url, self.token)
            if url and (not isinstance(url, str) or _origin(url) != _origin(API[self.kind])):
                raise ReviewError(f"{NAMES[self.kind]} named a next page on another host, so reading was stopped.")
            page = data.get("values") if self.kind == "bitbucket" and isinstance(data, dict) else data
            if not isinstance(page, list):
                raise ReviewError(f"The answer of {NAMES[self.kind]} could not be read.")
            yield from (row for row in page if isinstance(row, dict))


# ---------- comments ----------

def author(host: dict, commit: str | None, token: str) -> str | None:
    """The account that wrote a commit: the login on GitHub, the account id on Bitbucket; None when none is linked."""
    kind, repo = host["kind"], f"{host['owner']}/{host['name']}"
    if not commit:
        return None
    path = f"/repos/{repo}/commits/{commit}" if kind == "github" else f"/repositories/{repo}/commit/{commit}"
    data, _ = _get(kind, API[kind] + path, token)
    person = data.get("author") if isinstance(data, dict) else None
    person = person.get("user") if kind == "bitbucket" and isinstance(person, dict) else person
    found = person.get("login" if kind == "github" else "account_id") if isinstance(person, dict) else None
    return str(found) if found else None


def comments(host: dict, login: str, token: str, limit: int = 500) -> list[dict]:
    """The newest review comments of one account on lines of code, at most `limit`.

    `login`: on GitHub the login; on Bitbucket the account id, the UUID or, if only one account has it, the nickname.
    Reading also ends after MAX_REQUESTS requests, so a rare reviewer in a very busy repository can be cut short."""
    if not login.strip():
        raise ReviewError("The account name is missing.")
    find, out = _github if host["kind"] == "github" else _bitbucket, []
    if limit > 0:
        for comment in find(host, login.strip().casefold(), _Reader(host["kind"], token)):
            out.append(comment)
            if len(out) >= limit:
                break
    return out


def _path(host: dict) -> str:
    return f"{quote(host['owner'], safe='')}/{quote(host['name'], safe='')}"


def _user(row: dict) -> dict:
    return row["user"] if isinstance(row.get("user"), dict) else {}  # null for a deleted account


def _comment(row: dict, path, line, text, pr, date) -> dict | None:
    if not row.get("id") or not str(text or "").strip():
        return None
    return {"id": str(row["id"]), "path": str(path or ""), "line": line if type(line) is int else None,
            "text": str(text).strip(), "pr": pr, "date": str(date or "")[:10]}  # never the time of day


def _github(host: dict, login: str, reader: _Reader) -> Iterator[dict]:
    for row in reader.rows(f"/repos/{_path(host)}/pulls/comments?sort=created&direction=desc&per_page=100"):
        user = _user(row)
        if str(user.get("login")).casefold() != login or user.get("type") == "Bot":
            continue
        number = str(row.get("pull_request_url") or "").rsplit("/", 1)[-1]
        if found := _comment(row, row.get("path"), row.get("line") or row.get("original_line"), row.get("body"),
                             int(number) if number.isdecimal() else None, row.get("created_at")):
            yield found


def _bitbucket(host: dict, login: str, reader: _Reader) -> Iterator[dict]:
    base, accounts = f"/repositories/{_path(host)}/pullrequests", set()
    states = "&".join(f"state={s}" for s in ("OPEN", "MERGED", "DECLINED", "SUPERSEDED"))
    for pr in reader.rows(f"{base}?{states}&sort=-updated_on&pagelen=50"):
        if type(pr.get("id")) is not int or pr.get("comment_count") == 0:
            continue
        for row in reader.rows(f"{base}/{pr['id']}/comments?pagelen=100"):
            user, inline, content = _user(row), row.get("inline"), row.get("content")
            names = {str(user[k]).casefold() for k in ("account_id", "uuid", "nickname") if user.get(k)}
            if login not in names or user.get("type", "user") != "user" or row.get("deleted") or not isinstance(inline, dict):
                continue
            accounts.add(user.get("uuid") or user.get("account_id"))
            if len(accounts) > 1:
                raise ReviewError("Several Bitbucket accounts have this name. Use the account id instead.")
            text = content.get("raw") if isinstance(content, dict) else None
            if found := _comment(row, inline.get("path"), inline.get("to") or inline.get("from"), text, pr["id"],
                                 row.get("created_on")):
                yield found
