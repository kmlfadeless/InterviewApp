import re
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

from interview.errors import InvalidJobUrlError

_HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z][a-z0-9-]{0,62}$", re.I)
_IPV4_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


@dataclass(frozen=True)
class JobUrl:
    """A syntactically valid http(s) link to a job posting.

    Only checks the format — reachability is checked by `WebPageFetcher`.
    """

    value: str

    @property
    def host(self) -> str:
        return urlsplit(self.value).hostname or ""

    @classmethod
    def parse(cls, raw: str) -> "JobUrl":
        text = (raw or "").strip()
        if not text:
            raise InvalidJobUrlError("error.url_empty")
        invalid = InvalidJobUrlError("error.url_invalid", text=text)
        if any(ch.isspace() for ch in text):
            raise invalid
        if "://" not in text:
            text = "https://" + text  # people often paste "company.com/jobs/123"
        parts = urlsplit(text)
        if parts.scheme.lower() not in ("http", "https"):
            raise InvalidJobUrlError("error.url_scheme")
        host = parts.hostname or ""
        if not (_HOST_RE.match(host) or _IPV4_RE.match(host)):
            raise invalid
        return cls(urlunsplit((parts.scheme.lower(), parts.netloc, parts.path or "/", parts.query, "")))

    def __str__(self) -> str:
        return self.value
