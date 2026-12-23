"""Shared counters for the spending limits: MariaDB on the server, process memory otherwise.

Both stores keep small expiring key/value entries (no IPs, no content: keys hold the day and a salted visitor hash,
see `UsageGuard`). The MariaDB store keeps them across restarts and for every process; configure it with
`USAGE_DB_HOST`, `USAGE_DB_PORT` (3306), `USAGE_DB_NAME`, `USAGE_DB_USER` and `USAGE_DB_PASSWORD`. It creates its
table on first use and deletes expired entries itself (at most once an hour).
"""

import logging
import os
import queue
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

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

    def adjust(self, keys: list[str], delta: float, ttl: int) -> None:
        """Atomically add `delta` (may be negative) to every key; a total never goes below 0."""
        with self._lock:
            for key in keys:
                self._put(key, max(float(self._get(key) or 0) + delta, 0.0), ttl)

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


_SCHEMA = """
CREATE TABLE IF NOT EXISTS usage_kv (
    k VARCHAR(191) NOT NULL PRIMARY KEY,
    v VARCHAR(191) NOT NULL,
    expires_at DATETIME NOT NULL,
    KEY usage_kv_expires (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
"""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0)  # DATETIME columns hold UTC, naive


class MariaDbUsageStore:
    """The same counters in MariaDB (table `usage_kv`). Every operation is one short transaction that locks its rows
    (`SELECT … FOR UPDATE` after `INSERT IGNORE` of placeholder rows, keys in sorted order), so concurrent requests of
    all processes see consistent totals. Any database failure raises `UsageUnavailableError` (requests are refused)."""

    TIMEOUT = 5  # seconds for connecting, reading and writing
    POOL_SIZE = 8
    CLEANUP_EVERY = 3600  # seconds between deletions of expired entries

    def __init__(self, host: str, port: int, database: str, user: str, password: str):
        self._params = {
            "host": host,
            "port": port,
            "database": database,
            "user": user,
            "password": password,
            "connect_timeout": self.TIMEOUT,
            "read_timeout": self.TIMEOUT,
            "write_timeout": self.TIMEOUT,
            "charset": "utf8mb4",
            "autocommit": False,
        }
        self._pool: queue.LifoQueue[Any] = queue.LifoQueue(maxsize=self.POOL_SIZE)
        self._ready = False
        self._ready_lock = threading.Lock()
        self._last_cleanup = 0.0

    # ---------- connections ----------

    def _connect(self) -> Any:
        import pymysql  # only needed with a database configured

        return pymysql.connect(**self._params)

    @contextmanager
    def _transaction(self) -> Iterator[Any]:
        """A cursor inside one transaction: committed when the block succeeds, rolled back otherwise."""
        try:
            try:
                conn = self._pool.get_nowait()
                conn.ping(reconnect=True)
            except queue.Empty:
                conn = self._connect()
        except Exception as exc:  # noqa: BLE001 — connection refused, DNS, authentication …
            log.error("Usage database unavailable: %s", type(exc).__name__)
            raise UsageUnavailableError("usage.unavailable") from exc
        try:
            with conn.cursor() as cursor:
                yield cursor
            conn.commit()
        except Exception as exc:
            try:
                conn.rollback()
            except Exception:  # noqa: BLE001 — the connection is gone; it is not returned to the pool below
                conn = None
            if isinstance(exc, UsageUnavailableError):
                raise
            log.error("Usage database request failed: %s", type(exc).__name__)
            raise UsageUnavailableError("usage.unavailable") from exc
        finally:
            if conn is not None:
                try:
                    self._pool.put_nowait(conn)
                except queue.Full:
                    conn.close()

    def _setup(self) -> None:
        """Create the table once per process and delete expired entries at most once an hour."""
        if not self._ready:
            with self._ready_lock:
                if not self._ready:
                    with self._transaction() as cursor:
                        cursor.execute(_SCHEMA)
                    self._ready = True
        if time.monotonic() - self._last_cleanup > self.CLEANUP_EVERY:
            self._last_cleanup = time.monotonic()
            with self._transaction() as cursor:
                cursor.execute("DELETE FROM usage_kv WHERE expires_at <= %s", (_utc_now(),))

    @contextmanager
    def _locked(self, keys: list[str]) -> Iterator[tuple[Any, dict[str, Optional[str]]]]:
        """Lock `keys` (creating expired placeholders for missing ones) and yield the cursor and their live values."""
        self._setup()
        keys = sorted(set(keys))  # one lock order everywhere: no deadlocks between our own transactions
        with self._transaction() as cursor:
            now = _utc_now()
            cursor.executemany(
                "INSERT IGNORE INTO usage_kv (k, v, expires_at) VALUES (%s, '', '1970-01-01 00:00:00')",
                [(key,) for key in keys],
            )
            placeholders = ", ".join(["%s"] * len(keys))
            cursor.execute(f"SELECT k, v, expires_at FROM usage_kv WHERE k IN ({placeholders}) FOR UPDATE", keys)
            values = {key: (value if expires > now else None) for key, value, expires in cursor.fetchall()}
            yield cursor, {key: values.get(key) for key in keys}

    @staticmethod
    def _write(cursor: Any, key: str, value: Any, ttl: int) -> None:
        expires = _utc_now() + timedelta(seconds=ttl)
        cursor.execute("UPDATE usage_kv SET v = %s, expires_at = %s WHERE k = %s", (str(value), expires, key))

    # ---------- the store interface (see MemoryUsageStore) ----------

    def mget(self, keys: list[str]) -> list[Optional[str]]:
        self._setup()
        with self._transaction() as cursor:
            placeholders = ", ".join(["%s"] * len(keys))
            cursor.execute(
                f"SELECT k, v FROM usage_kv WHERE k IN ({placeholders}) AND expires_at > %s", [*keys, _utc_now()]
            )
            values = dict(cursor.fetchall())
        return [values.get(key) for key in keys]

    def adjust(self, keys: list[str], delta: float, ttl: int) -> None:
        with self._locked(keys) as (cursor, values):
            for key in keys:
                self._write(cursor, key, repr(max(float(values[key] or 0) + delta, 0.0)), ttl)

    def add_within(self, limits: list[tuple[str, float]], amount: float, ttl: int) -> Optional[str]:
        with self._locked([key for key, _ in limits]) as (cursor, values):
            for key, limit in limits:
                if float(values[key] or 0) + amount > limit + EPSILON:
                    return key
            for key, _ in limits:
                self._write(cursor, key, repr(float(values[key] or 0) + amount), ttl)
        return None

    def incr(self, key: str, ttl: int) -> int:
        with self._locked([key]) as (cursor, values):
            value = int(float(values[key] or 0)) + 1
            self._write(cursor, key, value, ttl)
        return value

    def set(self, key: str, value: str, ttl: int, only_if_absent: bool = False) -> bool:
        with self._locked([key]) as (cursor, values):
            if only_if_absent and values[key] is not None:
                return False
            self._write(cursor, key, value, ttl)
        return True

    def delete_if_equals(self, key: str, value: str) -> None:
        with self._locked([key]) as (cursor, values):
            if values[key] == value:
                cursor.execute("DELETE FROM usage_kv WHERE k = %s", (key,))

    def claim(self, key: str, value: str, ttl: int, owner: str) -> bool:
        with self._locked([key]) as (cursor, values):
            current = values[key]
            if current is not None and not current.startswith(owner):
                return False
            self._write(cursor, key, value, ttl)
        return True


def default_usage_store():
    """MariaDB when configured, else process memory (with a warning: limits then reset on every restart)."""
    host = os.getenv("USAGE_DB_HOST")
    if host:
        return MariaDbUsageStore(
            host=host,
            port=int(os.getenv("USAGE_DB_PORT", "3306")),
            database=os.getenv("USAGE_DB_NAME", "interview_app"),
            user=os.getenv("USAGE_DB_USER", "interview_app"),
            password=os.getenv("USAGE_DB_PASSWORD", ""),
        )
    log.warning("USAGE_DB_HOST not set: spending limits are kept in memory and reset on restart.")
    return MemoryUsageStore()
