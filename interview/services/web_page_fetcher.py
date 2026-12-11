"""Imports ONE job posting from a supported job platform (`interview.models.job_url.JOB_BOARDS`).

There is no general web fetcher here: requests go only to the exact hosts in `FETCH_HOSTS`, with URLs built from ids
that `JobUrl` has validated. Defence in depth on every request (redirects included):
- https on port 443 only, host name checked against `FETCH_HOSTS` again right before sending;
- the host is resolved once and EVERY address must be public; the connection then goes to that checked address (the
  URL carries the IP), while TLS still verifies the certificate for the host name (SNI) — so a second DNS answer
  (DNS rebinding) is never used;
- no redirects followed automatically: each one is checked like a new request and must stay on the same host;
- no proxies from the environment, no cookies, no credentials, GET only, timeouts, a total deadline, size caps,
  a concurrency limit and rate limits;
- nothing referenced by a page (scripts, images, styles) is ever loaded; the content is reduced to plain text.
"""

import html
import ipaddress
import json
import re
import socket
import threading
import time
from collections import deque
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Optional
from urllib.parse import urljoin, urlsplit

import httpx

from interview.errors import PageUnavailableError
from interview.models.job_url import JobUrl

# The only hosts the importer ever connects to (exact names).
GREENHOUSE_API = "boards-api.greenhouse.io"
LEVER_API = {"jobs.lever.co": "api.lever.co", "jobs.eu.lever.co": "api.eu.lever.co"}
ASHBY_PAGES = "jobs.ashbyhq.com"
FETCH_HOSTS = frozenset({GREENHOUSE_API, *LEVER_API.values(), ASHBY_PAGES})

# Addresses that are public on paper but reach cloud-internal services, plus IPv6 ranges that embed IPv4 addresses.
_BLOCKED_IPS = {ipaddress.ip_address("168.63.129.16")}  # Azure wire server / metadata
_BLOCKED_NETS = [
    ipaddress.ip_network("64:ff9b::/96"),  # NAT64
    ipaddress.ip_network("64:ff9b:1::/48"),  # local NAT64
    ipaddress.ip_network("2002::/16"),  # 6to4
    ipaddress.ip_network("2001::/32"),  # Teredo
]
# Characters that can hide text from people but not from a model (prompt injection): controls, zero-width and
# bidirectional marks, Unicode "tag" characters.
_INVISIBLE_RE = re.compile(
    "[\x00-\x08\x0b-\x1f\x7f-\x9f\u00ad\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff\U000e0000-\U000e007f]"
)


def is_public_ip(address: str) -> bool:
    """True only for addresses on the public internet (not private, loopback, link-local, metadata, reserved, …)."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.scope_id:
            return False
        if ip.ipv4_mapped:
            return is_public_ip(str(ip.ipv4_mapped))
        if any(ip in net for net in _BLOCKED_NETS):
            return False
    if ip in _BLOCKED_IPS:
        return False
    return ip.is_global and not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified
    )


def clean_untrusted(text: str) -> str:
    """Third-party text, ready for a prompt: no invisible characters, whitespace collapsed."""
    return " ".join(_INVISIBLE_RE.sub("", text).split())


def _unavailable(detail: str) -> PageUnavailableError:
    """What every failed import looks like to the user; `detail` stays internal."""
    return PageUnavailableError("error.import_unavailable", detail=detail)


@dataclass
class WebPage:
    """Readable content of an imported job posting."""

    url: str
    title: str = ""
    text: str = ""
    job_posting_titles: list[str] = field(default_factory=list)  # from the platform's API or JobPosting JSON-LD


# ---------- HTML to text ----------


class _PageParser(HTMLParser):
    """Collects <title>, visible text and JSON-LD blocks; skips scripts, styles, other non-text and hidden elements
    (text a visitor can't see is a classic place for instructions aimed at a model)."""

    _SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "head", "object", "embed", "canvas", "math"}
    _VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
    _INLINE = {
        "a",
        "abbr",
        "b",
        "bdi",
        "bdo",
        "cite",
        "code",
        "em",
        "i",
        "kbd",
        "mark",
        "q",
        "s",
        "small",
        "span",
        "strong",
        "sub",
        "sup",
        "time",
        "u",
        "var",
    }  # words around these stay together
    _HIDDEN_STYLE = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden|font-size\s*:\s*0(?![.\d]*[1-9])", re.I)

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: list[str] = []
        self.text_parts: list[str] = []
        self.json_ld: list[str] = []
        self._skip_depth = 0
        self._hidden_tag: Optional[str] = None
        self._hidden_nesting = 0
        self._in_title = False
        self._in_json_ld = False

    def _is_hidden(self, attrs: dict[str, Optional[str]]) -> bool:
        return (
            "hidden" in attrs
            or (attrs.get("aria-hidden") or "").lower() == "true"
            or bool(self._HIDDEN_STYLE.search(attrs.get("style") or ""))
        )

    def handle_starttag(self, tag: str, attrs: list[Any]) -> None:
        values = {name.lower(): value for name, value in attrs}
        if self._hidden_tag:
            self._hidden_nesting += tag == self._hidden_tag
            return
        if tag not in self._INLINE:
            self.text_parts.append(" ")
        if tag == "title":
            self._in_title = True
        elif tag == "script" and (values.get("type") or "").lower() == "application/ld+json":
            self._in_json_ld = True
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag not in self._VOID and tag != "html" and tag != "body" and self._is_hidden(values):
            self._hidden_tag, self._hidden_nesting = tag, 1

    def handle_endtag(self, tag: str) -> None:
        if self._hidden_tag:
            if tag == self._hidden_tag:
                self._hidden_nesting -= 1
                if not self._hidden_nesting:
                    self._hidden_tag = None
            return
        if tag not in self._INLINE:
            self.text_parts.append(" ")
        if tag == "title":
            self._in_title = False
        elif tag == "script":
            self._in_json_ld = False
        if tag in self._SKIP and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        elif self._in_json_ld:
            self.json_ld.append(data)
        elif not self._skip_depth and not self._hidden_tag:
            self.text_parts.append(data)


def html_to_text(fragment: str) -> str:
    """Visible text of an HTML fragment (a description from an API or from JSON-LD), as one clean line."""
    parser = _PageParser()
    parser.feed(fragment or "")
    parser.close()
    return clean_untrusted("".join(parser.text_parts))


def _job_postings(blocks: list[str]) -> list[dict[str, Any]]:
    """schema.org JobPosting objects found in JSON-LD blocks (nested in @graph or lists too)."""
    postings: list[dict[str, Any]] = []

    def walk(node: Any, depth: int = 0) -> None:
        if depth > 20:
            return
        if isinstance(node, list):
            for item in node:
                walk(item, depth + 1)
        elif isinstance(node, dict):
            types = node.get("@type")
            types = types if isinstance(types, list) else [types]
            if "JobPosting" in types:
                postings.append(node)
            for value in node.values():
                if isinstance(value, (list, dict)):
                    walk(value, depth + 1)

    for block in blocks:
        try:
            walk(json.loads(block))
        except (json.JSONDecodeError, ValueError, RecursionError):
            continue
    return postings


def _job_posting_titles(blocks: list[str]) -> list[str]:
    titles = [p["title"].strip() for p in _job_postings(blocks) if isinstance(p.get("title"), str)]
    return list(dict.fromkeys(t for t in titles if t))  # de-duplicate, keep order


def _text(value: Any) -> str:
    return clean_untrusted(value) if isinstance(value, str) else ""


def _posting_text(title: str, facts: list[tuple[str, Any]], sections: list[tuple[str, str]]) -> str:
    """The posting as plain text for the detector prompt: title, short facts, then the description sections."""
    lines = [f"Job title: {title}"] if title else []
    lines += [f"{label}: {_text(value)}" for label, value in facts if _text(value)]
    for heading, body in sections:
        if body:
            lines.append(f"{heading}: {body}" if heading else body)
    return "\n".join(lines)


# ---------- rate and concurrency limits ----------


class FetchLimiter:
    """At most `max_concurrent` imports at once and a sliding-window rate per visitor and for the whole app
    (in memory: one container). Keeps the app from becoming a way to flood the job platforms."""

    def __init__(
        self,
        max_concurrent: int = 3,
        per_client: int = 5,
        total: int = 30,
        window_seconds: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.per_client, self.total, self.window, self.clock = per_client, total, window_seconds, clock
        self._slots = threading.BoundedSemaphore(max_concurrent)
        self._lock = threading.Lock()
        self._all: deque[float] = deque()
        self._clients: dict[str, deque[float]] = {}

    @contextmanager
    def slot(self, client: str) -> Iterator[None]:
        refused = PageUnavailableError("error.import_rate_limited")
        with self._lock:
            now = self.clock()
            for times in (self._all, *self._clients.values()):
                while times and times[0] <= now - self.window:
                    times.popleft()
            self._clients = {key: times for key, times in self._clients.items() if times}
            mine = self._clients.setdefault(client, deque())
            if len(self._all) >= self.total or len(mine) >= self.per_client:
                raise refused
            if not self._slots.acquire(blocking=False):
                raise refused
            self._all.append(now)
            mine.append(now)
        try:
            yield
        finally:
            self._slots.release()


LIMITER = FetchLimiter()  # shared by all sessions of the process


# ---------- the fetcher ----------


class WebPageFetcher:
    """Imports the posting behind a `JobUrl`: Greenhouse and Lever through their public job board APIs, Ashby from the
    posting page's JobPosting JSON-LD."""

    CONNECT_TIMEOUT = 5.0
    READ_TIMEOUT = 8.0
    TOTAL_TIMEOUT = 15.0  # for the whole import, redirects included
    MAX_REDIRECTS = 2
    MAX_JSON_BYTES = 1_000_000
    MAX_HTML_BYTES = 2_000_000
    MAX_TEXT_CHARS = 15_000  # keeps the LLM prompt small
    HEADERS = {
        # An honest client name: no browser impersonation (nothing that would get around a platform's bot rules).
        "User-Agent": "InterviewApp-JobImport/1.0 (single job posting requested by a user)",
        "Accept-Language": "en;q=0.9, de;q=0.8",
        "Accept-Encoding": "identity",  # sizes are capped on what arrives; no decompression surprises
    }

    def __init__(
        self,
        limiter: Optional[FetchLimiter] = None,
        transport: Optional[Callable[[], httpx.BaseTransport]] = None,
    ):
        self.limiter = limiter or LIMITER
        self._transport = transport or (lambda: httpx.HTTPTransport(retries=0, http2=False))

    def fetch(self, url: JobUrl, client: str = "") -> WebPage:
        """`client` identifies the visitor for the rate limit."""
        importer = {"greenhouse": self._greenhouse, "lever": self._lever, "ashby": self._ashby}.get(url.board.key)
        if importer is None:
            raise _unavailable("no_importer")
        with self.limiter.slot(client or "anonymous"):
            deadline = time.monotonic() + self.TOTAL_TIMEOUT
            try:
                page = importer(url, deadline)
            except PageUnavailableError:
                raise
            except httpx.TimeoutException:
                raise _unavailable("timeout") from None
            except (httpx.HTTPError, OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
                raise _unavailable(type(exc).__name__) from None
        if not page.title and not page.text:
            raise _unavailable("no_content")
        page.text = page.text[: self.MAX_TEXT_CHARS]
        return page

    # ---------- platforms ----------

    def _greenhouse(self, url: JobUrl, deadline: float) -> WebPage:
        # Job Board API: https://developers.greenhouse.io/job-board.html (public, no key)
        data = self._get_json(f"https://{GREENHOUSE_API}/v1/boards/{url.board_name}/jobs/{url.posting_id}", deadline)
        title = _text(data.get("title"))
        location = (data.get("location") or {}).get("name") if isinstance(data.get("location"), dict) else None
        content = data.get("content")
        description = html_to_text(html.unescape(content)) if isinstance(content, str) else ""
        text = _posting_text(
            title, [("Company", data.get("company_name")), ("Location", location)], [("", description)]
        )
        return WebPage(url=url.value, title=title, text=text, job_posting_titles=[title] if title else [])

    def _lever(self, url: JobUrl, deadline: float) -> WebPage:
        # Postings API: https://github.com/lever/postings-api (public, no key; EU accounts on api.eu.lever.co)
        api = LEVER_API[url.host]
        data = self._get_json(f"https://{api}/v0/postings/{url.board_name}/{url.posting_id}?mode=json", deadline)
        title = _text(data.get("text"))
        categories = data.get("categories") if isinstance(data.get("categories"), dict) else {}
        sections = [("", _text(data.get("descriptionPlain")))]
        for item in data.get("lists") or []:
            if isinstance(item, dict) and isinstance(item.get("content"), str):
                sections.append((_text(item.get("text")), html_to_text(item["content"])))
        sections.append(("", _text(data.get("additionalPlain"))))
        facts = [(label, categories.get(key)) for label, key in (("Location", "location"), ("Team", "team"))]
        facts.append(("Employment type", categories.get("commitment")))
        text = _posting_text(title, facts, sections)
        return WebPage(url=url.value, title=title, text=text, job_posting_titles=[title] if title else [])

    def _ashby(self, url: JobUrl, deadline: float) -> WebPage:
        # Ashby's public API returns a company's whole job board at once (megabytes); the posting page carries the
        # one posting as schema.org JobPosting JSON-LD, which is all we use of it.
        page_url = f"https://{ASHBY_PAGES}/{url.board_name}/{url.posting_id}"
        parser = _PageParser()
        parser.feed(self._get(page_url, "text/html", ("text/html",), self.MAX_HTML_BYTES, deadline))
        parser.close()
        postings = _job_postings(parser.json_ld)
        if not postings:
            raise _unavailable("no_job_posting_data")
        posting = postings[0]
        title = _text(posting.get("title"))
        org = posting.get("hiringOrganization")
        company = org.get("name") if isinstance(org, dict) else None
        description = posting.get("description")
        facts = [("Company", company), ("Employment type", posting.get("employmentType"))]
        text = _posting_text(title, facts, [("", html_to_text(description) if isinstance(description, str) else "")])
        return WebPage(url=url.value, title=title, text=text, job_posting_titles=[title] if title else [])

    # ---------- guarded HTTP ----------

    def _get_json(self, url: str, deadline: float) -> dict[str, Any]:
        raw = self._get(url, "application/json", ("application/json",), self.MAX_JSON_BYTES, deadline)
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise _unavailable("unexpected_json")
        return data

    def _get(self, url: str, accept: str, content_types: tuple[str, ...], max_bytes: int, deadline: float) -> str:
        """GET with the whole policy applied to the URL and to every redirect; returns the decoded body."""
        first_host = urlsplit(url).hostname
        for _ in range(self.MAX_REDIRECTS + 1):
            host, target = self._checked_target(url, first_host)
            ip = self._resolve_public(host)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise _unavailable("timeout")
            timeout = httpx.Timeout(
                min(self.READ_TIMEOUT, remaining), connect=min(self.CONNECT_TIMEOUT, remaining), pool=1.0
            )
            ip_host = f"[{ip}]" if ":" in ip else ip
            request = httpx.Request(
                "GET",
                f"https://{ip_host}{target}",  # connect to the checked address, nowhere else
                headers={**self.HEADERS, "Accept": accept, "Host": host},
                extensions={"sni_hostname": host, "timeout": timeout.as_dict()},  # TLS verifies the host name
            )
            with httpx.Client(transport=self._transport(), trust_env=False, follow_redirects=False) as client:
                response = client.send(request, stream=True)
                try:
                    if response.is_redirect:
                        location = response.headers.get("location", "")
                        if not location:
                            raise _unavailable("redirect_without_location")
                        url = urljoin(url, location)
                        continue
                    if response.status_code != 200:
                        raise _unavailable(f"http_{response.status_code}")
                    content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                    if content_type not in content_types:
                        raise _unavailable("content_type")
                    body = self._read_limited(response, max_bytes, deadline)
                    return body.decode(response.encoding or "utf-8", errors="replace")
                finally:
                    response.close()
        raise _unavailable("too_many_redirects")

    @staticmethod
    def _checked_target(url: str, required_host: Optional[str]) -> tuple[str, str]:
        """(host, path + query) of a URL that may be requested: https, port 443, no credentials, an allowed host —
        the same one as the first request, so a redirect can't lead anywhere else."""
        parts = urlsplit(url)
        try:
            port = parts.port
        except ValueError:
            raise _unavailable("bad_url") from None
        host = parts.hostname or ""
        if (
            parts.scheme != "https"
            or port not in (None, 443)
            or parts.username is not None
            or parts.password is not None
            or host not in FETCH_HOSTS
            or host != required_host
            or not url.isascii()
            or any(ch.isspace() for ch in url)
        ):
            raise _unavailable("target_not_allowed")
        return host, (parts.path or "/") + (f"?{parts.query}" if parts.query else "")

    @staticmethod
    def _resolve_public(host: str) -> str:
        """Resolves `host` once; refuses it unless every address is public. Returns the address to connect to."""
        try:
            infos = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        except (socket.gaierror, UnicodeError):
            raise _unavailable("dns") from None
        addresses = list(dict.fromkeys(str(info[4][0]) for info in infos))
        if not addresses or not all(is_public_ip(address) for address in addresses):
            raise _unavailable("non_public_address")
        return addresses[0]

    @staticmethod
    def _read_limited(response: httpx.Response, max_bytes: int, deadline: float) -> bytes:
        declared = response.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > max_bytes:
            raise _unavailable("too_large")
        chunks, size = [], 0
        for chunk in response.iter_bytes():
            size += len(chunk)
            if size > max_bytes:
                raise _unavailable("too_large")
            if time.monotonic() > deadline:
                raise _unavailable("timeout")
            chunks.append(chunk)
        return b"".join(chunks)
