"""Shared counters for the spending limits: a local SQLite database (Python's built-in `sqlite3`).

The database lives in one file (`USAGE_DB_PATH`, by default in the system's temporary directory) and is created with
its schema on first use. It holds only what the limits need: keys made of the UTC day, a kind and a salted HMAC of the
visitor's IP (never the IP itself, never interview content or CVs), numeric totals and lock tokens, each with an expiry
(the end of its UTC day plus an hour). Expired rows are ignored at once and deleted regularly.

Every operation opens its own connection, so the threads of parallel evaluations never share one, and every write is
one `BEGIN IMMEDIATE` transaction: SQLite lets one writer in at a time (also across processes), so checking and
reserving both budgets, or settling both, happens as a single atomic step. Any database error rolls the transaction
back and raises `UsageUnavailableError`: requests are then refused rather than counted wrongly (fail closed).

Streamlit Community Cloud may reset local storage (restart, redeploy): the counters then start again from zero. That
is accepted; the OpenRouter key's own credit limit stays the last safeguard.
"""

import logging
import os
import sqlite3
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Optional, Union

from interview.errors import UsageUnavailableError

log = logging.getLogger(__name__)

# Floating-point slack when comparing totals with limits.
EPSILON = 1e-9

DEFAULT_DB_PATH = Path(tempfile.gettempdir()) / "interviewapp" / "usage.sqlite3"

_SCHEMA = (
    "CREATE TABLE IF NOT EXISTS usage ("
    " key TEXT PRIMARY KEY,"
    " value TEXT NOT NULL,"
    " expires_at REAL NOT NULL"  # Unix time (seconds)
    ") WITHOUT ROWID",
    "CREATE INDEX IF NOT EXISTS usage_expires_at ON usage (expires_at)",
)


class MemoryUsageStore:
    """In-process counters with expiry, with the same interface: for tests only (the app always uses SQLite)."""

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


class SqliteUsageStore:
    """The counters in a SQLite file. Thread-safe: one connection per operation, one transaction per write."""

    TIMEOUT = 5.0  # seconds to wait for another writer before giving up (then the request is refused)
    CLEANUP_INTERVAL = 600  # seconds between deletions of expired rows

    def __init__(self, path: Union[str, Path] = DEFAULT_DB_PATH, clock: Callable[[], float] = time.time):
        self.path = Path(path)
        self.clock = clock
        self._ready = False
        self._setup_lock = threading.Lock()
        self._next_cleanup = 0.0

    # ---------- connection, schema, cleanup ----------

    def _open(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=self.TIMEOUT, isolation_level=None)  # transactions are explicit
        conn.execute(f"PRAGMA busy_timeout = {int(self.TIMEOUT * 1000)}")
        return conn

    def _setup(self) -> None:
        """Create the directory, the database and its schema once (idempotent, also with other processes)."""
        with self._setup_lock:
            if self._ready:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            conn = self._open()
            try:
                try:  # readers needn't wait for the writer; kept in the file once set
                    conn.execute("PRAGMA journal_mode = WAL")
                except sqlite3.OperationalError:  # another process is setting up the same file right now
                    pass
                conn.execute("BEGIN IMMEDIATE")  # waits for other writers (busy_timeout), unlike the PRAGMA
                for statement in _SCHEMA:
                    conn.execute(statement)
                conn.execute("COMMIT")
            finally:
                conn.close()
            self._ready = True

    @contextmanager
    def _transaction(self, write: bool) -> Iterator[sqlite3.Connection]:
        """One connection and one transaction; any error rolls it back and becomes `UsageUnavailableError`."""
        conn: Optional[sqlite3.Connection] = None
        try:
            self._setup()
            conn = self._open()
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield conn
            conn.execute("COMMIT")
        except (sqlite3.Error, OSError) as exc:
            if conn is not None and conn.in_transaction:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
            log.error("Usage database error: %s", type(exc).__name__)
            raise UsageUnavailableError("usage.unavailable") from exc
        finally:
            if conn is not None:
                conn.close()
        if write:
            self._cleanup()

    def _cleanup(self) -> None:
        """Delete expired rows, at most every `CLEANUP_INTERVAL` seconds (they are ignored meanwhile anyway)."""
        now = self.clock()
        if now < self._next_cleanup:
            return
        self._next_cleanup = now + self.CLEANUP_INTERVAL
        try:
            conn = self._open()
            try:
                conn.execute("DELETE FROM usage WHERE expires_at <= ?", (now,))
            finally:
                conn.close()
        except sqlite3.Error as exc:  # only housekeeping: the next write tries again
            log.warning("Could not delete expired usage rows: %s", type(exc).__name__)
            self._next_cleanup = 0.0

    def _get(self, conn: sqlite3.Connection, key: str) -> Optional[str]:
        row = conn.execute("SELECT value FROM usage WHERE key = ? AND expires_at > ?", (key, self.clock())).fetchone()
        return row[0] if row else None

    def _put(self, conn: sqlite3.Connection, key: str, value: Any, ttl: int) -> None:
        conn.execute(
            "INSERT INTO usage (key, value, expires_at) VALUES (?, ?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value, expires_at = excluded.expires_at",
            (key, str(value), self.clock() + ttl),
        )

    # ---------- the store interface (see MemoryUsageStore) ----------

    def mget(self, keys: list[str]) -> list[Optional[str]]:
        with self._transaction(write=False) as conn:
            return [self._get(conn, key) for key in keys]

    def add_within(self, limits: list[tuple[str, float]], amount: float, ttl: int) -> Optional[str]:
        with self._transaction(write=True) as conn:
            for key, limit in limits:
                if float(self._get(conn, key) or 0) + amount > limit + EPSILON:
                    return key  # nothing written: the transaction commits no change
            for key, _ in limits:
                self._put(conn, key, float(self._get(conn, key) or 0) + amount, ttl)
            return None

    def adjust(self, keys: list[str], delta: float, ttl: int) -> None:
        with self._transaction(write=True) as conn:
            for key in keys:
                self._put(conn, key, max(float(self._get(conn, key) or 0) + delta, 0.0), ttl)

    def incr(self, key: str, ttl: int) -> int:
        with self._transaction(write=True) as conn:
            value = int(self._get(conn, key) or 0) + 1
            self._put(conn, key, value, ttl)
            return value

    def set(self, key: str, value: str, ttl: int, only_if_absent: bool = False) -> bool:
        with self._transaction(write=True) as conn:
            if only_if_absent and self._get(conn, key) is not None:
                return False
            self._put(conn, key, value, ttl)
            return True

    def delete_if_equals(self, key: str, value: str) -> None:
        with self._transaction(write=True) as conn:
            conn.execute("DELETE FROM usage WHERE key = ? AND value = ?", (key, value))

    def claim(self, key: str, value: str, ttl: int, owner: str) -> bool:
        with self._transaction(write=True) as conn:
            current = self._get(conn, key)
            if current is not None and not current.startswith(owner):
                return False
            self._put(conn, key, value, ttl)
            return True


def default_usage_store() -> SqliteUsageStore:
    """The SQLite store at `USAGE_DB_PATH` (default: in the system's temporary directory)."""
    return SqliteUsageStore(os.getenv("USAGE_DB_PATH") or DEFAULT_DB_PATH)
