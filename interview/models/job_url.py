"""Links to single job postings on a fixed set of job platforms.

Only exact host names from `JOB_BOARDS` are accepted: no wildcards, no other subdomains, no other sites. A link
must also have the path of ONE posting on that platform; the canonical link is rebuilt from the validated ids, so
tracking parameters and anything else in the pasted text never travel further.
"""

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

from interview.errors import InvalidJobUrlError, UnsupportedJobBoardError

MAX_URL_LENGTH = 2048
_HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}$")
_UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_SLUG = r"[A-Za-z0-9_-]{1,100}"  # company / board names: no dots, no percent signs, nothing to traverse with


@dataclass(frozen=True)
class JobBoard:
    """A supported job platform and what a link to one posting looks like there."""

    key: str
    name: str
    hosts: tuple[str, ...]
    path: "re.Pattern[str]"  # the whole path of one posting; groups `board` and `id`
    canonical: str  # format string with {host}, {board}, {id}


# Exact host names only, and only platforms that offer their postings for automated retrieval (public job board APIs
# or posting pages open to robots). LinkedIn, Indeed, StepStone and the Arbeitsagentur forbid it in their terms, so
# they are deliberately absent: links there are "not supported" and the visitor pastes the description.
JOB_BOARDS: tuple[JobBoard, ...] = (
    JobBoard(
        "greenhouse",
        "Greenhouse",
        ("boards.greenhouse.io", "job-boards.greenhouse.io"),
        re.compile(rf"/(?P<board>{_SLUG})/jobs/(?P<id>\d{{1,20}})/?"),
        "https://{host}/{board}/jobs/{id}",
    ),
    JobBoard(
        "lever",
        "Lever",
        ("jobs.lever.co", "jobs.eu.lever.co"),
        re.compile(rf"/(?P<board>{_SLUG})/(?P<id>{_UUID})(?:/apply)?/?"),
        "https://{host}/{board}/{id}",
    ),
    JobBoard(
        "ashby",
        "Ashby",
        ("jobs.ashbyhq.com",),
        re.compile(rf"/(?P<board>{_SLUG})/(?P<id>{_UUID})(?:/application)?/?"),
        "https://{host}/{board}/{id}",
    ),
)

_BOARDS_BY_HOST = {host: board for board in JOB_BOARDS for host in board.hosts}


@dataclass(frozen=True)
class JobUrl:
    """A validated link to ONE job posting on a supported platform (`JOB_BOARDS`), in canonical form.

    Parsing needs no network; `WebPageFetcher` imports the posting.
    """

    value: str  # canonical link, rebuilt from the validated parts
    board: JobBoard
    host: str  # the exact supported host name the link used
    posting_id: str
    board_name: str  # the company's board token

    @classmethod
    def parse(cls, raw: Optional[str]) -> "JobUrl":
        text = (raw or "").strip()
        if not text:
            raise InvalidJobUrlError("error.url_empty")
        invalid = InvalidJobUrlError("error.url_invalid", text=text[:200])
        # ASCII only: no look-alike letters (IDN homographs), no full-width dots, no control or invisible characters.
        if len(text) > MAX_URL_LENGTH or not text.isascii() or not text.isprintable() or " " in text or "\\" in text:
            raise invalid
        if "://" not in text:
            text = "https://" + text  # people often paste "jobs.lever.co/acme/…"
        parts = urlsplit(text)
        if parts.scheme.lower() != "https":
            raise InvalidJobUrlError("error.url_scheme")
        netloc = parts.netloc.lower()
        if "@" in netloc:  # credentials, or a decoy host in front of the real one
            raise invalid
        try:
            port = parts.port
        except ValueError:
            raise invalid from None
        if port not in (None, 443):
            raise invalid
        host = netloc[: -len(":443")] if port == 443 else netloc
        if not _HOST_RE.match(host):  # also rejects IP literals, brackets, a trailing dot, an empty host
            raise invalid
        board = _BOARDS_BY_HOST.get(host)
        if board is None:
            raise UnsupportedJobBoardError("error.url_unsupported_board")

        match = board.path.fullmatch(parts.path)
        if match is None:
            raise InvalidJobUrlError("error.url_not_posting")
        posting_id, board_name = match["id"], match["board"]
        value = board.canonical.format(host=host, board=board_name, id=posting_id)
        return cls(value=value, board=board, host=host, posting_id=posting_id, board_name=board_name)

    def __str__(self) -> str:
        return self.value
