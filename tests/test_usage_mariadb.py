"""The spending counters on a real MariaDB under concurrency. Skipped unless `TEST_MARIADB_PORT` names the port of a
throwaway server on 127.0.0.1 (README, "Development checks"); never uses the app's own `USAGE_DB_*` settings."""

import os
import socket
import threading
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import pymysql
import pytest

from interview.errors import BudgetExceededError, ServiceBudgetExceededError
from interview.models import Position
from interview.services import AnswerEvaluator
from interview.services.usage_guard import UsageGuard, UsageLimits
from interview.services.usage_store import MariaDbUsageStore
from tests.test_usage import BudgetConnector, _answers, _connector, _reply

PORT = os.getenv("TEST_MARIADB_PORT")
pytestmark = pytest.mark.skipif(not PORT, reason="TEST_MARIADB_PORT not set (needs a throwaway MariaDB)")

HOST, USER, PASSWORD = "127.0.0.1", "root", "localtest"
THREADS, ROUNDS = 8, 10
_getaddrinfo = socket.getaddrinfo  # conftest blocks it for every test


@pytest.fixture
def new_store(monkeypatch) -> Iterator[Callable[[], MariaDbUsageStore]]:
    """Stores (as of separate processes) on one new database, dropped afterwards."""

    def loopback_only(host, *args, **kwargs):
        assert host == HOST, "only the local test database may be reached"
        return _getaddrinfo(host, *args, **kwargs)

    monkeypatch.setattr(socket, "getaddrinfo", loopback_only)
    name = f"usage_test_{uuid.uuid4().hex}"
    admin = pymysql.connect(host=HOST, port=int(PORT), user=USER, password=PASSWORD, autocommit=True)
    stores = []

    def create() -> MariaDbUsageStore:
        stores.append(MariaDbUsageStore(HOST, int(PORT), name, USER, PASSWORD))
        return stores[-1]

    with admin, admin.cursor() as cursor:
        cursor.execute(f"CREATE DATABASE {name} CHARACTER SET utf8mb4")
        try:
            yield create
        finally:
            for store in stores:
                while not store._pool.empty():
                    store._pool.get_nowait().close()
            cursor.execute(f"DROP DATABASE {name}")


def in_parallel(action: Callable[[int], Any], threads: int = THREADS) -> list[Any]:
    """Run `action(0..threads-1)` at the same moment; the results, an exception in place of a failed one's."""
    start, results = threading.Barrier(threads), [None] * threads

    def run(i: int) -> None:
        start.wait()
        try:
            results[i] = action(i)
        except Exception as exc:  # noqa: BLE001 — asserted by the test
            results[i] = exc

    workers = [threading.Thread(target=run, args=(i,)) for i in range(threads)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    return results


def test_parallel_updates_of_the_same_keys_all_succeed(new_store):
    stores = [new_store(), new_store()]
    for n in range(ROUNDS):
        keys = [f"visitor{n}", f"all{n}"]
        for _ in range(2):  # rows missing, then existing
            assert (
                in_parallel(lambda i, k=keys: stores[i % 2].add_within([(key, 99) for key in k], 1, 60))
                == [None] * THREADS
            )
        assert (
            in_parallel(lambda i, k=keys: stores[i % 2].adjust(k[:: 1 if i % 4 < 2 else -1], -1, 60))
            == [None] * THREADS
        )
        assert [float(value) for value in stores[0].mget(keys)] == [THREADS, THREADS]


def test_parallel_attempts_are_counted_and_one_lock_claim_wins(new_store):
    store = new_store()
    for n in range(ROUNDS):
        assert sorted(in_parallel(lambda i, n=n: store.incr(f"failed{n}", 60))) == list(range(1, THREADS + 1))
        won = in_parallel(lambda i, n=n: store.set(f"lock{n}", f"t{i}", 60, only_if_absent=True))
        assert sorted(won) == [False] * (THREADS - 1) + [True]
        in_parallel(lambda i, n=n: store.delete_if_equals(f"lock{n}", f"t{i}"))
        assert store.mget([f"lock{n}"]) == [None]


def test_a_connection_closed_by_the_server_is_replaced_with_the_same_settings(new_store):
    store, other = new_store(), new_store()
    assert store.incr("count", 60) == 1
    with store._transaction() as cursor:
        cursor.execute("SELECT CONNECTION_ID()")
        ((old,),) = cursor.fetchall()
    with other._transaction() as cursor:
        cursor.execute(f"KILL {old}")
    assert store.incr("count", 60) == 2
    with store._transaction() as cursor:
        cursor.execute("SELECT CONNECTION_ID(), @@tx_isolation")
        ((new, isolation),) = cursor.fetchall()
    assert new != old and isolation == "READ-COMMITTED"


def test_cleanup_and_reuse_of_expired_rows_do_not_deadlock(new_store):
    writer, cleaners = new_store(), [new_store(), new_store()]
    keys = list("abcdef")
    for store in (writer, *cleaners):
        store._setup()
    for _ in range(ROUNDS * 4):  # a rarer interleaving: about one round in ten deadlocked
        with writer._transaction() as cursor:
            cursor.executemany("REPLACE INTO usage_kv VALUES (%s, '1', '2020-01-01')", [(key,) for key in keys])
        results = in_parallel(lambda i: cleaners[i]._delete_expired() if i < 2 else writer.adjust(keys, 1, 60))
        assert results == [None] * THREADS
        assert [float(value) for value in writer.mget(keys)] == [THREADS - 2] * len(keys)


def test_parallel_requests_are_sent_exactly_as_the_visitor_budget_allows(new_store):
    store = new_store()
    for n in range(ROUNDS):
        guard = UsageGuard(store, f"visitor {n}", UsageLimits(hash_salt="pepper", service=1000))
        connector, sent = _connector(guard, _reply(None))  # no cost reported: the reservation stays charged
        price = connector.max_cost("s", "u", 2_000)
        guard.limits = UsageLimits(daily=price * 3.5, hash_salt="pepper", service=1000)
        results = in_parallel(lambda i, c=connector: c.complete("s", "u", max_tokens=2_000))
        assert len(sent) == results.count("hi") == 3  # neither more nor fewer than fit
        assert sum(isinstance(result, BudgetExceededError) for result in results) == THREADS - 3
        assert guard.status()[0] == pytest.approx(price * 3)


def test_different_visitors_share_the_app_wide_budget(new_store):
    for _ in range(3):
        store = new_store()
        store.set("warm", "1", 60)
        limits = UsageLimits(daily=1, hash_salt="pepper", service=0.10)
        guards = [UsageGuard(store, f"visitor {i}", limits) for i in range(THREADS)]
        with store._transaction() as cursor:
            cursor.execute("DELETE FROM usage_kv")
        results = in_parallel(lambda i, g=guards: g[i].reserve(0.03))
        assert sum(isinstance(result, ServiceBudgetExceededError) for result in results) == THREADS - 3
        assert guards[0].status()[2] == pytest.approx(0.09)


def test_parallel_evaluations_send_each_answer_once_and_settle_all(new_store):
    store = new_store()
    guard = UsageGuard(store, "visitor", UsageLimits(daily=1, hash_salt="pepper", service=1))
    for n in range(1, 6):
        connector = BudgetConnector(guard, cost=0.001)
        result = AnswerEvaluator(connector=connector).evaluate_all(_answers(8), Position("Dev"))
        assert [evaluation.score for evaluation in result.evaluations] == [7] * 8
        assert len(connector.sent) == len(set(connector.sent)) == 8
        assert guard.status()[0] == guard.status()[2] == pytest.approx(n * 8 * 0.001)
