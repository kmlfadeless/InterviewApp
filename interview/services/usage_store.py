"""Shared counters for the spending limits: Upstash Redis (REST API) in production, process memory otherwise.

Upstash's free tier is persistent and shared by every app instance, and works over plain HTTPS (no Redis driver).
Configure it with `UPSTASH_REDIS_REST_URL` and `UPSTASH_REDIS_REST_TOKEN` (Streamlit secrets or `.env`).
"""

import logging
import os
import threading
import time
from typing import Any, Optional

import httpx

from interview.errors import UsageUnavailableError

log = logging.getLogger(__name__)

# Floating-point slack when comparing totals with limits.
EPSILON = 1e-9


class MemoryUsageStore:
    """In-process counters with expiry. Lost on restart and not shared between instances: local runs and tests only."""

    def __init__(self) -> None:
        self._data: dict[str, tuple[str, float]] = {}  # key -> (value, expires at, time.monotonic())
        self._lock = threading.Lock()

    def _get(self, key: str) -> Optional[str]:
        item = self._data.get(key)
        if item and item[1] <= time.monotonic():
            del self._data[key]
            return None
        return item[0] if item else None

    def _put(self, key: str, value: Any, ttl: int) -> None:
        self._data[key] = (str(value), time.monotonic() + ttl)

    def mget(self, keys: list[str]) -> list[Optional[str]]:
        with self._lock:
            return [self._get(key) for key in keys]

    def add_within(self, limits: list[tuple[str, float]], amount: float, ttl: int) -> Optional[str]:
        """Atomically add `amount` to every key if each stays within its limit; else change nothing and return the
        first key whose limit it would exceed."""
        with self._lock:
            for key, limit in limits:
                if float(self._get(key) or 0) + amount > limit + EPSILON:
                    return key
            for key, _ in limits:
                self._put(key, float(self._get(key) or 0) + amount, ttl)
            return None

    def adjust(self, keys: list[str], delta: float, ttl: int) -> None:
        """Atomically add `delta` (may be negative) to every key; a total never goes below 0."""
        with self._lock:
            for key in keys:
                self._put(key, max(float(self._get(key) or 0) + delta, 0.0), ttl)

    def incr(self, key: str, ttl: int) -> int:
        with self._lock:
            value = int(self._get(key) or 0) + 1
            self._put(key, value, ttl)
            return value

    def set(self, key: str, value: str, ttl: int, only_if_absent: bool = False) -> bool:
        with self._lock:
            if only_if_absent and self._get(key) is not None:
                return False
            self._put(key, value, ttl)
            return True

    def delete_if_equals(self, key: str, value: str) -> None:
        with self._lock:
            if self._get(key) == value:
                del self._data[key]

    def claim(self, key: str, value: str, ttl: int, owner: str) -> bool:
        """Set `key` to `value` if it is absent or its value starts with `owner` (taken over); else leave it."""
        with self._lock:
            current = self._get(key)
            if current is not None and not current.startswith(owner):
                return False
            self._put(key, value, ttl)
            return True


# Deletes the key only while it still holds our value (a lock that expired and was taken by someone else stays).
_DELETE_IF_EQUALS = "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) end return 0"


# Sets the key unless another owner holds it (the value doesn't start with ARGV[3]); returns 1 when set.
_CLAIM = (
    "local v = redis.call('get', KEYS[1]) "
    "if v and string.sub(v, 1, string.len(ARGV[3])) ~= ARGV[3] then return 0 end "
    "redis.call('set', KEYS[1], ARGV[1], 'EX', ARGV[2]) return 1"
)


# Adds ARGV[1] to every key (expiry ARGV[2] seconds) only if each total stays within its limit (ARGV[2 + i]);
# returns the 1-based index of the first key that would exceed its limit, or 0 when added. One script: atomic.
_ADD_WITHIN = (
    "for i = 1, #KEYS do "
    "if tonumber(redis.call('get', KEYS[i]) or '0') + tonumber(ARGV[1]) > tonumber(ARGV[2 + i]) + 1e-9 "
    "then return i end end "
    "for i = 1, #KEYS do redis.call('incrbyfloat', KEYS[i], ARGV[1]) redis.call('expire', KEYS[i], ARGV[2]) end "
    "return 0"
)


# Adds ARGV[1] (may be negative) to every key, never below 0, with expiry ARGV[2] seconds. One script: atomic.
_ADJUST = (
    "for i = 1, #KEYS do "
    "if tonumber(redis.call('incrbyfloat', KEYS[i], ARGV[1])) < 0 then redis.call('set', KEYS[i], '0') end "
    "redis.call('expire', KEYS[i], ARGV[2]) end "
    "return 1"
)


class UpstashUsageStore:
    """The same counters in Upstash Redis through its REST API. Any failure raises `UsageUnavailableError`."""

    TIMEOUT = 5.0

    def __init__(self, url: str, token: str, transport: Optional[httpx.BaseTransport] = None):
        self._client = httpx.Client(
            base_url=url.rstrip("/"),
            headers={"Authorization": f"Bearer {token}"},
            timeout=self.TIMEOUT,
            transport=transport,
        )

    def _pipeline(self, *commands: list[Any]) -> list[Any]:
        try:
            response = self._client.post("/pipeline", json=[[str(part) for part in cmd] for cmd in commands])
            response.raise_for_status()
            items = response.json()
            errors = [item["error"] for item in items if "error" in item]
            if errors or len(items) != len(commands):
                raise ValueError(errors or "unexpected reply")
            return [item.get("result") for item in items]
        except Exception as exc:  # noqa: BLE001 — network, HTTP or Redis errors: refuse rather than guess
            log.error("Usage store request failed: %s", exc)
            raise UsageUnavailableError("usage.unavailable") from exc

    def mget(self, keys: list[str]) -> list[Optional[str]]:
        return self._pipeline(["MGET", *keys])[0]

    def add_within(self, limits: list[tuple[str, float]], amount: float, ttl: int) -> Optional[str]:
        keys = [key for key, _ in limits]
        args = [repr(float(amount)), ttl, *(repr(float(limit)) for _, limit in limits)]
        blocked = int(self._pipeline(["EVAL", _ADD_WITHIN, len(keys), *keys, *args])[0] or 0)
        return keys[blocked - 1] if blocked else None

    def adjust(self, keys: list[str], delta: float, ttl: int) -> None:
        self._pipeline(["EVAL", _ADJUST, len(keys), *keys, repr(float(delta)), ttl])

    def incr(self, key: str, ttl: int) -> int:
        return int(self._pipeline(["INCR", key], ["EXPIRE", key, ttl])[0])

    def set(self, key: str, value: str, ttl: int, only_if_absent: bool = False) -> bool:
        command = ["SET", key, value, "EX", ttl] + (["NX"] if only_if_absent else [])
        return self._pipeline(command)[0] == "OK"

    def delete_if_equals(self, key: str, value: str) -> None:
        self._pipeline(["EVAL", _DELETE_IF_EQUALS, 1, key, value])

    def claim(self, key: str, value: str, ttl: int, owner: str) -> bool:
        return int(self._pipeline(["EVAL", _CLAIM, 1, key, value, ttl, owner])[0] or 0) == 1


def default_usage_store():
    """Upstash when configured, else process memory (with a warning: limits then reset on every restart)."""
    url, token = os.getenv("UPSTASH_REDIS_REST_URL"), os.getenv("UPSTASH_REDIS_REST_TOKEN")
    if url and token:
        return UpstashUsageStore(url, token)
    log.warning("UPSTASH_REDIS_REST_URL/TOKEN not set: spending limits are kept in memory and reset on restart.")
    return MemoryUsageStore()
