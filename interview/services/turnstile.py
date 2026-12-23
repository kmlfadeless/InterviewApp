"""Bot protection: Cloudflare Turnstile, checked on the server before a session may use the AI.

The start page shows the Turnstile widget (`views/components/turnstile.py`); its single-use token is sent here and
redeemed once at Cloudflare's Siteverify endpoint with the widget's secret key. A session counts as verified only when
Siteverify answers `success`, the token was issued for this app's `action` and for one of the expected hostnames.

Without `TURNSTILE_SECRET_KEY` the check is off (local runs, tests). Network errors and unexpected answers fail
closed: the session stays unverified and may try again. Neither the token nor the secret is ever logged.
"""

import logging
import os
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

import httpx

log = logging.getLogger(__name__)

SITEVERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
# The widget created in the Cloudflare dashboard for interview.lozhkin.dev (public by design: it is sent to browsers).
DEFAULT_SITE_KEY = "0x4AAAAAAG-Ltye79cOAMHyh"
DEFAULT_HOSTNAMES = ("interview.lozhkin.dev",)
ACTION = "interview"  # the widget's `data-action`; Siteverify reports it back, so a token for another form is refused


class Verification(StrEnum):
    PASSED = "passed"
    REJECTED = "rejected"  # invalid, expired, reused, or issued for another action or hostname: solve it again
    UNAVAILABLE = "unavailable"  # Siteverify could not be asked or gave no usable answer: try again later


@dataclass(frozen=True)
class TurnstileConfig:
    site_key: str
    secret_key: str
    hostnames: frozenset[str]
    action: str = ACTION

    @classmethod
    def from_env(cls) -> TurnstileConfig | None:
        """The check is on when `TURNSTILE_SECRET_KEY` is set. `TURNSTILE_SITE_KEY` and `TURNSTILE_HOSTNAMES` (comma
        separated) default to the production widget and host."""
        secret = os.getenv("TURNSTILE_SECRET_KEY", "").strip()
        if not secret:
            return None
        hostnames = os.getenv("TURNSTILE_HOSTNAMES", "") or ",".join(DEFAULT_HOSTNAMES)
        return cls(
            site_key=os.getenv("TURNSTILE_SITE_KEY", "").strip() or DEFAULT_SITE_KEY,
            secret_key=secret,
            hostnames=frozenset(name.strip().lower() for name in hostnames.split(",") if name.strip()),
        )


class TurnstileVerifier:
    """Redeems one visitor's tokens. `remote_ip` (the visitor's address, if known) goes to Siteverify as `remoteip`."""

    TIMEOUT = 10.0  # seconds
    MAX_TOKEN_LENGTH = 2048  # Turnstile tokens are at most 2048 characters

    def __init__(
        self, config: TurnstileConfig, remote_ip: str | None = None, transport: httpx.BaseTransport | None = None
    ):
        self.config = config
        self.remote_ip = remote_ip
        self._transport = transport  # tests inject an `httpx.MockTransport`

    @property
    def site_key(self) -> str:
        return self.config.site_key

    @property
    def action(self) -> str:
        return self.config.action

    def verify(self, token: str) -> Verification:
        if not isinstance(token, str) or not token or len(token) > self.MAX_TOKEN_LENGTH:
            return Verification.REJECTED  # not worth a request: Siteverify would refuse it
        form = {"secret": self.config.secret_key, "response": token}
        if self.remote_ip:
            form["remoteip"] = self.remote_ip
        try:
            # No environment proxies: the secret goes straight to Cloudflare.
            with httpx.Client(timeout=self.TIMEOUT, trust_env=False, transport=self._transport) as client:
                response = client.post(SITEVERIFY_URL, data=form)
            response.raise_for_status()
            answer = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("Turnstile Siteverify failed: %s", type(exc).__name__)
            return Verification.UNAVAILABLE
        return self._judge(answer)

    def _judge(self, answer: Any) -> Verification:
        if not isinstance(answer, dict):
            log.warning("Turnstile Siteverify gave an unexpected answer")
            return Verification.UNAVAILABLE
        codes = [str(code) for code in answer.get("error-codes") or [] if isinstance(code, str)][:5]
        if answer.get("success") is not True:
            if "internal-error" in codes:
                log.warning("Turnstile Siteverify internal error")
                return Verification.UNAVAILABLE
            log.info("Turnstile token rejected: %s", ",".join(codes) or "no reason given")
            return Verification.REJECTED
        if answer.get("action") != self.config.action:
            log.info("Turnstile token rejected: issued for another action")
            return Verification.REJECTED
        hostname = answer.get("hostname")
        if not isinstance(hostname, str) or hostname.lower() not in self.config.hostnames:
            log.info("Turnstile token rejected: issued for an unexpected hostname")
            return Verification.REJECTED
        return Verification.PASSED
