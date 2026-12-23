"""Daily per-visitor spending limit for OpenRouter, plus an app-wide daily cap.

Every OpenRouter request goes through `OpenRouterConnector.complete`, which first `reserve()`s an estimated cost
(`REQUEST_RESERVATION_USD`) and, after it, `settle()`s the reservation with the actual cost OpenRouter reports
(`usage.cost`, USD). The reservation is atomic and counts against both the visitor's and the app-wide total at once,
so parallel requests can't be admitted past a limit; the settlement adjusts both totals in one atomic step too, and
always those of the day the reservation was made (a request running over 00:00 UTC is settled on the day that was
charged, not on the new one). Requests on this branch have no output cap, so a request that costs more than its
reservation still adds the difference afterwards. Totals are kept per UTC day, so they reset at 00:00 UTC. Visitors are identified by a salted hash of their IP address: no IP, no
interview content is stored. The controller wraps each AI operation in `operation()`, a per-visitor lock, so one
visitor can't run several at once. The OpenRouter key's own credit limit (set on openrouter.ai) stays the last resort.
"""

import hashlib
import hmac
import logging
import os
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Callable, Optional

from openai import APIStatusError

from interview.errors import BudgetExceededError, BusyError, ServiceBudgetExceededError, UsageLimitError

log = logging.getLogger(__name__)

Clock = Callable[[], datetime]


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        log.warning("%s is not a number; using %s", name, default)
        return default


@dataclass(frozen=True)
class Reservation:
    """What `UsageGuard.reserve` charged: the amount and the exact counters (the visitor's and the app-wide one of
    that UTC day), so `settle` corrects those counters even when the day has changed since."""

    amount: float
    keys: tuple[str, ...]
    expires_at: datetime  # when those counters expire: the end of their day plus an hour


@dataclass(frozen=True)
class UsageLimits:
    """The limits (USD per UTC day) and secrets, from environment variables (Streamlit secrets become env vars)."""

    daily: float = 0.10  # per visitor
    elevated: float = 1.00  # per visitor after a valid access code: in total, not on top of `daily`
    service: float = 5.00  # all visitors together
    unknown_cost: float = 0.01  # charged at least when the real cost of a request can't be known
    reservation: float = 0.01  # reserved before every request (no output cap here: an estimate, not a bound)
    max_code_attempts: int = 5  # wrong access codes per visitor and day
    access_code: Optional[str] = None  # never shown; unset = no access code can be entered
    hash_salt: str = ""  # makes stored visitor hashes useless without the secret
    contact_email: str = "kostiantyn@lozhkin.dev"

    @classmethod
    def from_env(cls) -> "UsageLimits":
        unknown_cost = _env_float("UNKNOWN_COST_USD", cls.unknown_cost)
        return cls(
            daily=_env_float("DAILY_LIMIT_USD", cls.daily),
            elevated=_env_float("ELEVATED_DAILY_LIMIT_USD", cls.elevated),
            service=_env_float("SERVICE_DAILY_LIMIT_USD", cls.service),
            unknown_cost=unknown_cost,
            reservation=_env_float("REQUEST_RESERVATION_USD", unknown_cost),
            access_code=os.getenv("ACCESS_CODE") or None,
            hash_salt=os.getenv("USAGE_HASH_SALT", ""),
            contact_email=os.getenv("CONTACT_EMAIL", cls.contact_email),
        )


class AccessCodeResult(str, Enum):
    ACCEPTED = "accepted"
    WRONG = "wrong"
    LOCKED = "locked"  # too many wrong attempts today
    UNAVAILABLE = "unavailable"  # no access code is configured


def normalize_code(code: str) -> bytes:
    """Access codes compare case-insensitively and without surrounding whitespace."""
    return (code or "").strip().casefold().encode("utf-8")


class UsageGuard:
    """Spending accounting for one visitor. The store is shared by all visitors (see `usage_store.py`)."""

    LOCK_TTL = 600  # seconds: a crashed operation can't block the visitor for longer
    SERVICE = "all"  # visitor key of the app-wide total

    def __init__(self, store, ip_address: Optional[str], limits: Optional[UsageLimits] = None, clock: Clock = _utc_now):
        self.store = store
        self.limits = limits or UsageLimits.from_env()
        self.clock = clock
        # Without an IP (localhost, or a proxy that hides it) visitors share one "unknown" budget: the safe side.
        # Anything but a string (e.g. Streamlit's test harness on newer Pythons) counts as unknown too.
        raw = (ip_address if isinstance(ip_address, str) and ip_address else "unknown").encode("utf-8")
        self.visitor = hmac.new(self.limits.hash_salt.encode("utf-8"), raw, hashlib.sha256).hexdigest()[:32]

    # ---------- keys, all per UTC day ----------

    def _now(self) -> datetime:
        return self.clock().astimezone(timezone.utc)  # the day always changes at 00:00 UTC

    def _day(self) -> str:
        return self._now().date().isoformat()

    def _expires_at(self) -> datetime:
        """The next UTC midnight plus an hour: today's counters expire then, so old days clean themselves up."""
        now = self._now()
        midnight = datetime.combine(now.date() + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
        return midnight + timedelta(hours=1)

    def _ttl(self, expires_at: Optional[datetime] = None) -> int:
        """Seconds until `expires_at` (default: the end of today's counters), at least one."""
        return max(int(((expires_at or self._expires_at()) - self._now()).total_seconds()), 1)

    def _key(self, kind: str, visitor: Optional[str] = None) -> str:
        return f"usage:{self._day()}:{kind}:{visitor or self.visitor}"

    # ---------- limits ----------

    def status(self) -> tuple[float, bool, float]:
        """(USD spent today, whether an access code raised today's limit, USD spent by everyone today)."""
        spent, elevated, service = self.store.mget(
            [self._key("spent"), self._key("elevated"), self._key("spent", self.SERVICE)]
        )
        return float(spent or 0), bool(elevated), float(service or 0)

    def _limit_error(self, elevated: bool) -> BudgetExceededError:
        limit = self.limits.elevated if elevated else self.limits.daily
        can_unlock = not elevated and self.limits.access_code is not None
        key = "usage.elevated_limit_reached" if elevated else "usage.limit_reached"
        return BudgetExceededError(key, offer_access_code=can_unlock, limit=f"{limit:.2f}")

    def check(self) -> None:
        """Refuse when today's limit is already reached (the visitor's or the app-wide one). Requests themselves are
        admitted by `reserve()`; this tells whether anything at all can still run."""
        spent, elevated, service = self.status()
        if service >= self.limits.service - 1e-9:
            raise ServiceBudgetExceededError("usage.service_limit_reached")
        if spent >= (self.limits.elevated if elevated else self.limits.daily) - 1e-9:
            raise self._limit_error(elevated)

    def reserve(self, amount: Optional[float] = None) -> Reservation:
        """Before a request: atomically add `amount` (default: `limits.reservation`) to the visitor's and the app-wide
        total, or refuse it if either would go over its limit. Returns the reservation for `settle()`."""
        amount = max(float(self.limits.reservation if amount is None else amount), 0.0)
        elevated = bool(self.store.mget([self._key("elevated")])[0])
        limit = self.limits.elevated if elevated else self.limits.daily
        visitor_key, service_key = self._key("spent"), self._key("spent", self.SERVICE)
        expires_at = self._expires_at()
        limits = [(visitor_key, limit), (service_key, self.limits.service)]
        blocked = self.store.add_within(limits, amount, self._ttl(expires_at))
        if blocked == service_key:
            raise ServiceBudgetExceededError("usage.service_limit_reached")
        if blocked is not None:
            raise self._limit_error(elevated)
        return Reservation(amount, (visitor_key, service_key), expires_at)

    def settle(self, reservation: Reservation, cost: Optional[float] = None, error: Optional[Exception] = None) -> None:
        """After a request: replace the reservation with the actual cost, on the counters it was charged to. A request
        OpenRouter refused (4xx) is free. After a timeout, a lost connection, a server error or a reply without a
        usable cost the cost is unknown: the reservation stays charged, and at least `unknown_cost`."""
        reserved = reservation.amount
        unknown = max(reserved, self.limits.unknown_cost)
        if error is not None:
            refused = isinstance(error, UsageLimitError) or (
                isinstance(error, APIStatusError) and error.status_code < 500
            )
            actual = 0.0 if refused else unknown
            if not refused:
                log.warning("OpenRouter request failed (%s); charging %s", type(error).__name__, actual)
        elif cost is None or cost < 0:
            log.warning("OpenRouter reply without a usable cost; charging %s", unknown)
            actual = unknown
        else:
            actual = cost
        self._add(actual - reserved, reservation.keys, reservation.expires_at)

    def _add(self, delta: float, keys: Optional[tuple[str, ...]] = None, expires_at: Optional[datetime] = None) -> None:
        """Add `delta` to the visitor's and the app-wide total (default: today's) in one atomic step, never below 0."""
        if abs(delta) < 1e-12:
            return
        keys = keys or (self._key("spent"), self._key("spent", self.SERVICE))
        try:
            self.store.adjust(list(keys), delta, self._ttl(expires_at))
        except UsageLimitError:  # the store is down: the reservation stays charged (the safe side)
            log.error("Could not settle a cost difference of %.6f", delta)

    # ---------- one AI operation at a time ----------

    @contextmanager
    def operation(self, session: Optional[str] = None) -> Iterator[None]:
        """Per-visitor lock around one AI operation (which may make several requests, even in parallel).

        `session` identifies the browser session. Streamlit's fast reruns start a new run of a session as soon as the
        user interacts, while the old run is still in its request (e.g. typing a link, then clicking Fetch: one rerun
        for the field, one for the button). Such a run takes the lock over from its own session instead of being
        refused; only another session (tab) of the same visitor gets `BusyError`."""
        owner = f"{session}:" if session else ""
        key, token = f"usage:lock:{self.visitor}", owner + secrets.token_hex(8)
        acquired = (
            self.store.claim(key, token, self.LOCK_TTL, owner)
            if owner
            else self.store.set(key, token, self.LOCK_TTL, only_if_absent=True)
        )
        if not acquired:
            raise BusyError("usage.busy")
        try:
            yield
        finally:
            try:
                self.store.delete_if_equals(key, token)  # a newer run that took the lock over keeps it
            except UsageLimitError:  # expires by itself after LOCK_TTL
                log.exception("Could not release the operation lock")

    # ---------- access code ----------

    def unlock(self, code: str) -> tuple[AccessCodeResult, int]:
        """Check an access code; a valid one raises today's limit to `elevated` (in total) until 00:00 UTC.
        Returns the result and the attempts left today."""
        if not self.limits.access_code:
            return AccessCodeResult.UNAVAILABLE, 0
        failed_key = self._key("failed_codes")
        failed = int(self.store.mget([failed_key])[0] or 0)
        if failed >= self.limits.max_code_attempts:
            return AccessCodeResult.LOCKED, 0
        if hmac.compare_digest(normalize_code(code), normalize_code(self.limits.access_code)):
            self.store.set(self._key("elevated"), "1", self._ttl())
            return AccessCodeResult.ACCEPTED, self.limits.max_code_attempts - failed
        failed = self.store.incr(failed_key, self._ttl())
        left = max(self.limits.max_code_attempts - failed, 0)
        return (AccessCodeResult.WRONG if left else AccessCodeResult.LOCKED), left
