import ipaddress
import json
import socket
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, List

import httpx

from interview.errors import CHECK_LINK_HINT, PageUnavailableError
from interview.models.job_url import JobUrl


@dataclass
class WebPage:
    """Readable content of a downloaded page."""

    url: str
    title: str = ""
    text: str = ""
    job_posting_titles: List[str] = field(default_factory=list)  # from schema.org JobPosting JSON-LD


class _PageParser(HTMLParser):
    """Collects <title>, visible text and JSON-LD blocks; skips scripts, styles and other non-text."""

    _SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "head"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title_parts: List[str] = []
        self.text_parts: List[str] = []
        self.json_ld: List[str] = []
        self._skip_depth = 0
        self._in_title = False
        self._in_json_ld = False

    def handle_starttag(self, tag: str, attrs: List[Any]) -> None:
        if tag == "title":
            self._in_title = True
        elif tag == "script" and dict(attrs).get("type", "").lower() == "application/ld+json":
            self._in_json_ld = True
        if tag in self._SKIP:
            self._skip_depth += 1

    def handle_endtag(self, tag: str) -> None:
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
        elif not self._skip_depth and data.strip():
            self.text_parts.append(data.strip())


def _job_posting_titles(blocks: List[str]) -> List[str]:
    titles: List[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            types = node.get("@type")
            types = types if isinstance(types, list) else [types]
            if "JobPosting" in types and isinstance(node.get("title"), str):
                titles.append(node["title"].strip())
            for value in node.values():
                if isinstance(value, (list, dict)):
                    walk(value)

    for block in blocks:
        try:
            walk(json.loads(block))
        except (json.JSONDecodeError, ValueError):
            continue
    return list(dict.fromkeys(t for t in titles if t))  # de-duplicate, keep order


class WebPageFetcher:
    """Downloads a job posting page and reduces it to text, refusing anything that isn't a public web page."""

    TIMEOUT_SECONDS = 10
    MAX_BYTES = 3_000_000
    MAX_TEXT_CHARS = 15_000  # keeps the LLM prompt small
    HEADERS = {
        # Many career sites reject unknown clients, so present a regular browser.
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                      "(KHTML, like Gecko) Chrome/130.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
        "Accept-Language": "en;q=0.9",
    }

    def fetch(self, url: JobUrl) -> WebPage:
        try:
            with httpx.Client(
                headers=self.HEADERS,
                timeout=self.TIMEOUT_SECONDS,
                follow_redirects=True,
                event_hooks={"request": [self._reject_private_host]},  # also runs for every redirect
            ) as client, client.stream("GET", str(url)) as response:
                if response.status_code == 404:
                    raise PageUnavailableError(f"The page was not found (404). {CHECK_LINK_HINT}")
                if response.status_code >= 400:
                    raise PageUnavailableError(
                        f"The website refused the request (HTTP {response.status_code}). {CHECK_LINK_HINT}"
                    )
                content_type = response.headers.get("content-type", "").lower()
                if "html" not in content_type and "text/plain" not in content_type:
                    raise PageUnavailableError(f"The link doesn't point to a web page. {CHECK_LINK_HINT}")
                raw = self._read_limited(response)
                encoding = response.encoding or "utf-8"
        except PageUnavailableError:
            raise
        except httpx.TimeoutException:
            raise PageUnavailableError(f"The website took too long to respond. {CHECK_LINK_HINT}") from None
        except httpx.HTTPError:
            raise PageUnavailableError(f"The website could not be reached. {CHECK_LINK_HINT}") from None

        page = self._parse(str(response.url), raw.decode(encoding, errors="replace"))
        if not page.text and not page.job_posting_titles:
            raise PageUnavailableError(f"The page has no readable content. {CHECK_LINK_HINT}")
        return page

    def _read_limited(self, response: httpx.Response) -> bytes:
        chunks, size = [], 0
        for chunk in response.iter_bytes():
            chunks.append(chunk)
            size += len(chunk)
            if size >= self.MAX_BYTES:
                break
        return b"".join(chunks)

    def _parse(self, url: str, html: str) -> WebPage:
        parser = _PageParser()
        parser.feed(html)
        text = " ".join(" ".join(parser.text_parts).split())
        return WebPage(
            url=url,
            title=" ".join("".join(parser.title_parts).split()),
            text=text[: self.MAX_TEXT_CHARS],
            job_posting_titles=_job_posting_titles(parser.json_ld),
        )

    @staticmethod
    def _reject_private_host(request: httpx.Request) -> None:
        """Block localhost / private-network targets so a pasted link can't probe the local network."""
        host = request.url.host
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror:
            raise PageUnavailableError(f"The website “{host}” does not exist. {CHECK_LINK_HINT}") from None
        for info in infos:
            ip = ipaddress.ip_address(info[4][0])
            if not ip.is_global:
                raise PageUnavailableError(f"Links to local or private network addresses are not allowed. {CHECK_LINK_HINT}")
