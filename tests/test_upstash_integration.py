"""Opt-in: the Upstash store's Lua scripts against a real Redis, through an Upstash-compatible REST endpoint.

Skipped unless `UPSTASH_INTEGRATION_URL` and `UPSTASH_INTEGRATION_TOKEN` point at a disposable local test endpoint,
e.g. Redis behind serverless-redis-http (README, "Development checks"). Never point them at the production database:
the tests write and delete keys.
"""

import os
import secrets
import socket
import threading
from datetime import datetime, timedelta, timezone

import pytest

from interview.errors import BudgetExceededError
from interview.services.usage_guard import UsageGuard, UsageLimits
from interview.services.usage_store import UpstashUsageStore

URL, TOKEN = os.getenv("UPSTASH_INTEGRATION_URL"), os.getenv("UPSTASH_INTEGRATION_TOKEN")
REAL_GETADDRINFO = socket.getaddrinfo  # captured before conftest blocks name resolution for the job importer

pytestmark = pytest.mark.skipif(not (URL and TOKEN), reason="no local Upstash-compatible test endpoint configured")


class Clock:
    def __init__(self, now: datetime):
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def store(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", REAL_GETADDRINFO)  # this test talks to the local endpoint only
    return UpstashUsageStore(URL, TOKEN)


def guard(store, clock: Clock, **limits) -> UsageGuard:
    ip = f"198.51.100.{secrets.randbelow(250)}-{secrets.token_hex(4)}"  # fresh counters for every test
    return UsageGuard(store, ip, UsageLimits(hash_salt=secrets.token_hex(8), **limits), clock=clock)


def test_reservation_is_all_or_nothing_and_settles_atomically(store):
    g = guard(store, Clock(datetime(2026, 11, 6, 12, tzinfo=timezone.utc)), service=1000.0)
    first = g.reserve(0.06)
    with pytest.raises(BudgetExceededError):
        g.reserve(0.06)
    assert g.status()[0] == pytest.approx(0.06)
    g.settle(first, cost=0.01)
    assert g.status()[0] == pytest.approx(0.01)
    g.settle(g.reserve(0.05), cost=0.0)
    assert g.status()[0] == pytest.approx(0.01)


def test_settlement_never_goes_below_zero_and_sets_the_expiry(store):
    g = guard(store, Clock(datetime(2026, 11, 6, 12, tzinfo=timezone.utc)), service=1000.0)
    reservation = g.reserve(0.05)
    store.adjust(list(reservation.keys), -1.0, 60)
    assert [float(v) for v in store.mget(list(reservation.keys))] == [0.0, 0.0]
    store.adjust(list(reservation.keys), 0.0, 60)
    ttl = store._pipeline(["TTL", reservation.keys[0]])[0]
    assert 0 < int(ttl) <= 60


def test_settlement_over_midnight_goes_to_the_charged_day(store):
    clock = Clock(datetime(2026, 11, 6, 23, 59, 59, tzinfo=timezone.utc))
    g = guard(store, clock, service=1000.0)
    reservation = g.reserve(0.08)
    clock.now += timedelta(seconds=2)
    g.settle(reservation, cost=0.02)
    assert g.status()[0] == 0
    assert float(store.mget([reservation.keys[0]])[0]) == pytest.approx(0.02)


def test_parallel_reservations_never_overshoot(store):
    g = guard(store, Clock(datetime(2026, 11, 6, 12, tzinfo=timezone.utc)), service=1000.0)
    start, accepted = threading.Barrier(16), []

    def reserve():
        start.wait()
        try:
            accepted.append(g.reserve(0.03))
        except BudgetExceededError:
            pass

    threads = [threading.Thread(target=reserve) for _ in range(16)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(accepted) == 3
    assert g.status()[0] == pytest.approx(0.09)


def test_the_operation_lock_scripts_still_work(store):
    g = guard(store, Clock(datetime(2026, 11, 6, 12, tzinfo=timezone.utc)))
    with g.operation("session-a"), g.operation("session-a"):
        pass
    assert store.mget([f"usage:lock:{g.visitor}"]) == [None]
