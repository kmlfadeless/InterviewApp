"""Daily spending limits: reservations, UTC reset, access code, operation lock, the stores and the wiring."""

import json
import re
import threading
from datetime import UTC, datetime, timedelta, timezone
from types import SimpleNamespace

import httpx
import openai
import pytest

from interview.controllers import InterviewController, Stage
from interview.errors import (
    BudgetExceededError,
    BusyError,
    EvaluationRefusedError,
    ServiceBudgetExceededError,
    UsageLimitError,
    UsageUnavailableError,
)
from interview.i18n import Message
from interview.models import AnswerLength, Evaluation, InterviewResult, Language, Position, QuestionText
from interview.services import AnswerEvaluator, OpenRouterConnector
from interview.services.evaluator import _Refused
from interview.services.openrouter import response_cost
from interview.services.usage_guard import AccessCodeResult, Reservation, UsageGuard, UsageLimits
from interview.services.usage_store import MariaDbUsageStore, MemoryUsageStore
from tests.conftest import FakeCvAnalyzer, FakeDetector, FakeGenerator

LIMITS = UsageLimits(access_code="Open Sesame", hash_salt="pepper", service=5.00)  # app-wide cap tested separately
NOON = datetime(2026, 11, 6, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self, now: datetime = NOON):
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def store():
    return MemoryUsageStore()


@pytest.fixture
def clock():
    return Clock()


def guard(store, clock=None, ip="203.0.113.7", limits=LIMITS) -> UsageGuard:
    return UsageGuard(store, ip, limits, clock=clock or Clock())


# ---------- daily limit and cost accounting ----------


def test_requests_are_allowed_below_the_limit_and_refused_at_it(store, clock):
    g = guard(store, clock)
    g.check()
    g.settle(g.reserve(0.06), cost=0.06)
    g.check()  # $0.06 < $0.10
    g.settle(g.reserve(0.04), cost=0.04)  # reaches $0.10 exactly
    with pytest.raises(BudgetExceededError) as info:
        g.check()
    assert info.value.message == Message("usage.limit_reached", {"limit": "0.10"})
    assert info.value.offer_access_code


def test_a_reservation_that_could_overshoot_is_refused(store, clock):
    g = guard(store, clock)
    first = g.reserve(0.06)  # e.g. two answers evaluated in parallel
    with pytest.raises(BudgetExceededError):
        g.reserve(0.06)  # $0.12 would be over the limit: refused before it is sent
    second = g.reserve(0.04)
    assert g.status()[0] == pytest.approx(0.10)
    g.settle(first, cost=0.01)  # the actual cost replaces the reservation
    g.settle(second, cost=0.02)
    assert g.status()[0] == pytest.approx(0.03)


def test_unknown_cost_keeps_the_reservation_charged(store, clock):
    g = guard(store, clock)
    g.settle(g.reserve(0.02), cost=None)
    g.settle(g.reserve(0.02), cost=-1)
    assert g.status()[0] == pytest.approx(0.04)


def _status_error(status: int) -> openai.APIStatusError:
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    return openai.APIStatusError("error", response=httpx.Response(status, request=request), body=None)


def test_failed_requests_are_charged_only_when_the_cost_is_unknown(store, clock):
    g = guard(store, clock)
    g.settle(g.reserve(0.01), error=_status_error(400))  # refused by OpenRouter: not billed
    g.settle(g.reserve(0.01), error=_status_error(404))
    g.settle(g.reserve(0.01), error=BudgetExceededError("usage.limit_reached"))  # never sent
    assert g.status()[0] == pytest.approx(0)
    g.settle(g.reserve(0.01), error=_status_error(502))  # may have been processed: the reservation stays
    g.settle(g.reserve(0.01), error=openai.APITimeoutError(request=httpx.Request("POST", "https://openrouter.ai")))
    assert g.status()[0] == pytest.approx(0.02)


def test_visitors_have_separate_budgets_and_unknown_ips_share_one(store, clock):
    guard(store, clock, ip="203.0.113.7")._add(0.10)
    guard(store, clock, ip="198.51.100.1").check()
    guard(store, clock, ip=None)._add(0.10)
    with pytest.raises(BudgetExceededError):
        guard(store, clock, ip=None).check()


def test_the_app_wide_cap_stops_everyone(store, clock):
    limits = UsageLimits(service=0.15, access_code="x")
    guard(store, clock, ip="a", limits=limits).reserve(0.08)
    guard(store, clock, ip="b", limits=limits).reserve(0.07)
    with pytest.raises(ServiceBudgetExceededError) as info:
        guard(store, clock, ip="c", limits=limits).reserve(0.01)
    assert not info.value.offer_access_code  # an access code can't help
    elevated = guard(store, clock, ip="d", limits=limits)
    elevated.unlock("x")
    with pytest.raises(ServiceBudgetExceededError):  # not even with an access code
        elevated.reserve(0.01)


def test_spending_resets_at_utc_midnight(store):
    clock = Clock(datetime(2026, 11, 6, 23, 59, 59, tzinfo=UTC))
    g = guard(store, clock)
    g._add(0.10)
    assert g.unlock("open sesame")[0] == AccessCodeResult.ACCEPTED
    g._add(1.00)
    with pytest.raises(BudgetExceededError):
        g.check()
    clock.now += timedelta(seconds=1)  # 00:00:00 UTC
    g.check()
    assert g.status() == (0, False, 0)  # the access code was for that day only


def test_a_request_running_over_midnight_is_settled_on_the_day_it_was_charged(store):
    clock = Clock(datetime(2026, 11, 6, 23, 59, 59, tzinfo=UTC))
    g = guard(store, clock)
    reservation = g.reserve(0.08)
    clock.now += timedelta(seconds=2)  # the reply arrives at 00:00:01 UTC
    assert g.status() == (0, False, 0)  # a new day: nothing spent yet
    g.settle(reservation, cost=0.01)
    assert g.status() == (0, False, 0)  # the refund doesn't turn into credit for the new day
    old_day = store.mget(list(reservation.keys))
    assert [float(v) for v in old_day] == [pytest.approx(0.01), pytest.approx(0.01)]  # the old day: the actual cost


def test_a_settlement_never_takes_a_total_below_zero(store, clock):
    g = guard(store, clock)
    reservation = g.reserve(0.05)
    store.adjust(list(reservation.keys), -1.0, 60)  # e.g. the counters expired meanwhile
    g.settle(reservation, cost=0.0)
    assert g.status() == (0, False, 0)


def test_parallel_reservations_never_overshoot_the_limit(store, clock):
    g, start = guard(store, clock), threading.Barrier(20)
    accepted = []

    def reserve():
        start.wait()
        try:
            accepted.append(g.reserve(0.03))
        except BudgetExceededError:
            pass

    threads = [threading.Thread(target=reserve) for _ in range(20)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(accepted) == 3  # 3 x $0.03 fit into $0.10, a fourth would not
    assert g.status()[0] == pytest.approx(0.09)


def test_the_day_is_utc_whatever_the_local_time_zone(store):
    late_in_new_york = datetime(2026, 11, 6, 23, 30, tzinfo=timezone(timedelta(hours=-5)))  # 04:30 UTC on the 7th
    clock = Clock(late_in_new_york)
    g = guard(store, clock)
    assert g._key("spent").startswith("usage:2026-11-07:")
    assert 0 < g._ttl() <= 24 * 3600 + 3600


def test_no_ip_or_interview_content_is_stored(store, clock):
    g = guard(store, clock, ip="203.0.113.7")
    g._add(0.01)
    g.unlock("wrong")
    assert all("203.0.113.7" not in key for key in store._data)
    tomorrow = guard(store, Clock(NOON + timedelta(days=1)), ip="203.0.113.7")
    assert tomorrow.visitor != g.visitor  # the hashes of different days can't be linked
    assert {value for value, _ in store._data.values()} <= {"0.01", "1"}


# ---------- access code ----------


@pytest.mark.parametrize("code", ["Open Sesame", "open sesame", "  OPEN SESAME \n"])
def test_access_code_is_case_insensitive_and_trimmed(store, clock, code):
    assert guard(store, clock).unlock(code)[0] == AccessCodeResult.ACCEPTED


@pytest.mark.parametrize("code", ["", "Open", "OpenSesame", "Open  Sesame"])
def test_wrong_access_codes(store, clock, code):
    assert guard(store, clock).unlock(code)[0] == AccessCodeResult.WRONG


def test_elevated_limit_is_one_dollar_in_total(store, clock):
    g = guard(store, clock)
    g._add(0.10)
    g.unlock("Open Sesame")
    g._add(0.85)  # $0.95 in total
    g.check()
    g._add(0.05)  # $1.00 in total, not $1.10
    with pytest.raises(BudgetExceededError) as info:
        g.check()
    assert info.value.message == Message("usage.elevated_limit_reached", {"limit": "1.00"})
    assert not info.value.offer_access_code


def test_wrong_attempts_are_limited_per_day(store, clock):
    g = guard(store, clock)
    results = [g.unlock("guess")[0] for _ in range(LIMITS.max_code_attempts)]
    assert results[:-1] == [AccessCodeResult.WRONG] * (LIMITS.max_code_attempts - 1)
    assert results[-1] == AccessCodeResult.LOCKED
    assert g.unlock("Open Sesame") == (AccessCodeResult.LOCKED, 0)  # even the right code, until midnight
    assert guard(store, clock, ip="198.51.100.1").unlock("Open Sesame")[0] == AccessCodeResult.ACCEPTED
    clock.now += timedelta(days=1)
    assert g.unlock("Open Sesame")[0] == AccessCodeResult.ACCEPTED


def test_attempts_left_are_reported(store, clock):
    assert guard(store, clock).unlock("guess") == (AccessCodeResult.WRONG, LIMITS.max_code_attempts - 1)


def test_no_access_code_configured(store, clock):
    g = guard(store, clock, limits=UsageLimits())
    assert g.unlock("Open Sesame") == (AccessCodeResult.UNAVAILABLE, 0)
    g._add(0.10)
    with pytest.raises(BudgetExceededError) as info:
        g.check()
    assert not info.value.offer_access_code


def test_limits_and_secrets_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "secret")
    monkeypatch.setenv("DAILY_LIMIT_USD", "0.2")
    monkeypatch.setenv("SERVICE_DAILY_LIMIT_USD", "not a number")
    limits = UsageLimits.from_env()
    assert limits.access_code == "secret" and limits.daily == 0.2
    assert limits.elevated == 1.00 and limits.service == UsageLimits.service


# ---------- one AI operation at a time ----------


def test_one_operation_at_a_time_per_visitor(store, clock):
    first, second = guard(store, clock), guard(store, clock)  # e.g. two tabs
    with first.operation():
        with pytest.raises(BusyError), second.operation():
            pass
        with guard(store, clock, ip="198.51.100.1").operation():  # other visitors aren't affected
            pass
    with second.operation():  # released
        pass


def test_a_newer_run_of_the_same_session_takes_the_lock_over(store, clock):
    """Streamlit's fast reruns: a run is replaced while its request is still running (link typed, then Fetch
    clicked). The new run of that session isn't refused; another session (tab) of the visitor still is."""
    g = guard(store, clock)
    with g.operation("session-a"):  # the old run, still waiting for OpenRouter
        with g.operation("session-a"):  # the newer run takes over
            with pytest.raises(BusyError), g.operation("session-b"):
                pass
        # the old run ends after the newer one: the lock is already released, nothing to undo
    with g.operation("session-b"):
        pass


def test_an_old_run_ending_keeps_the_lock_of_the_newer_run(store, clock):
    g = guard(store, clock)
    old = g.operation("session-a")
    old.__enter__()
    with g.operation("session-a"):
        old.__exit__(None, None, None)  # the replaced run's request finishes first
        with pytest.raises(BusyError), g.operation("session-b"):
            pass


def test_the_lock_is_released_after_an_error(store, clock):
    g = guard(store, clock)
    with pytest.raises(RuntimeError), g.operation():
        raise RuntimeError("API down")
    with g.operation():
        pass


# ---------- connector ----------


def _connector(guard, reply=None, error=None):
    calls = []

    def create(**kwargs):
        calls.append(kwargs)
        if error:
            raise error
        return reply

    connector = OpenRouterConnector(api_key="test-key")
    connector._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    connector.usage = guard
    return connector, calls


def _reply(cost):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content="hi"))], usage=SimpleNamespace(cost=cost)
    )


def test_connector_records_the_actual_cost(store, clock):
    g = guard(store, clock)
    connector, _ = _connector(g, _reply(0.0042))
    assert connector.complete("s", "u") == "hi"
    assert g.status()[0] == pytest.approx(0.0042)


def test_connector_refuses_before_sending_when_the_limit_is_reached(store, clock):
    g = guard(store, clock)
    g._add(0.10)
    connector, calls = _connector(g, _reply(0.01))
    with pytest.raises(BudgetExceededError):
        connector.complete("s", "u")
    assert calls == []


def test_connector_charges_missing_cost_and_failed_requests(store, clock):
    g = guard(store, clock)
    connector, _ = _connector(g, SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="x"))]))
    connector.complete("s", "u", max_tokens=500)
    worst_case = connector.max_cost("s", "u", 500)
    assert g.status()[0] == pytest.approx(worst_case)
    with pytest.raises(openai.APIStatusError):
        _connector(g, error=_status_error(503))[0].complete("s", "u", max_tokens=500)
    assert g.status()[0] == pytest.approx(2 * worst_case)


def test_connector_bounds_and_routes_every_request(store, clock):
    connector, calls = _connector(guard(store, clock), _reply(0.001))
    connector.model = "mistralai/mistral-small-2603"
    connector.complete("s", "u", max_tokens=700)
    sent = calls[0]
    assert sent["max_tokens"] == 700
    assert sent["extra_body"]["provider"] == {
        "max_price": {"prompt": 0.15, "completion": 0.6},
        "zdr": True,
        "data_collection": "deny",
    }
    assert sent["extra_body"]["reasoning"] == {"effort": "none"}


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        (SimpleNamespace(cost=0.5), 0.5),
        (SimpleNamespace(cost="0.25"), 0.25),
        (SimpleNamespace(cost=None), None),
        (None, None),
        (SimpleNamespace(cost=True), None),
        (SimpleNamespace(cost="x"), None),
    ],
)
def test_response_cost(usage, expected):
    assert response_cost(SimpleNamespace(usage=usage)) == expected


def test_controller_puts_the_guard_on_every_connector(store, clock):
    g = guard(store, clock)
    controller = InterviewController({}, usage=g)
    services = (controller.generator, controller.evaluator, controller.detector, controller.cv_analyzer)
    services += (controller.cv_matcher, controller.summarizer)
    assert all(s.connector.usage is g for s in services)


# ---------- MariaDB store ----------


def test_unreachable_database_refuses_requests(clock):
    store = MariaDbUsageStore("127.0.0.1", 1, "interview_app", "interview_app", "x")  # nothing listens on port 1
    g = guard(store, clock)
    with pytest.raises(UsageUnavailableError):
        g.check()
    with pytest.raises(UsageUnavailableError):
        g.reserve(0.01)  # fail closed: nothing is sent without a reservation
    reservation = Reservation(0.01, (g._key("spent"), g._key("spent", g.SERVICE)), clock.now + timedelta(hours=1))
    g.settle(reservation, cost=0.005)  # a paid reply is still returned: the failure is logged


class FakeDatabase:
    """The `usage_kv` table in memory with real transactions: one at a time (like the row locks), changes visible to
    others only after commit, discarded on rollback. Understands exactly the statements `MariaDbUsageStore` sends.

    `lock_errors` lists what could deadlock with row locks in a real database: a transaction that locks a row shared
    first and exclusively later, or locks rows out of key order."""

    def __init__(self, fail_on_update: int = 0):
        self.rows: dict[str, tuple[str, datetime]] = {}
        self.lock = threading.Lock()
        self.commits = 0
        self.fail_on_update = fail_on_update  # raise on the n-th UPDATE (1-based); 0: never
        self.updates = 0
        self.lock_errors: list[str] = []

    def connect(self) -> FakeConnection:
        return FakeConnection(self)


class FakeConnection:
    def __init__(self, db: FakeDatabase):
        self.db, self.work = db, None
        self.alive, self.closed = True, False
        self.locks: dict[str, str] = {}  # row locks of the current transaction: key -> "shared" or "exclusive"

    def ping(self, reconnect: bool = False) -> None:
        assert not reconnect, "deprecated in PyMySQL"
        if not self.alive:
            raise OSError("server has gone away")

    def cursor(self) -> FakeCursor:
        return FakeCursor(self)

    def _begin(self) -> dict:
        if self.work is None:
            self.db.lock.acquire()
            self.work, self.locks = dict(self.db.rows), {}
        return self.work

    def lock_row(self, key: str, mode: str = "exclusive") -> None:
        held = self.locks.get(key)
        if held == "shared" and mode == "exclusive":
            self.db.lock_errors.append(f"{key}: shared lock upgraded")
        if held is None and self.locks and key < max(self.locks):
            self.db.lock_errors.append(f"{key}: locked after {max(self.locks)}")
        if held != "exclusive":
            self.locks[key] = mode

    def commit(self) -> None:
        if self.work is not None:
            self.db.rows, self.work = self.work, None
            self.db.commits += 1
            self.db.lock.release()

    def rollback(self) -> None:
        if self.work is not None:
            self.work = None
            self.db.lock.release()

    def close(self) -> None:
        self.closed = True
        self.rollback()


class FakeCursor:
    def __init__(self, conn: FakeConnection):
        self.conn, self.result = conn, []

    def __enter__(self) -> FakeCursor:
        return self

    def __exit__(self, *exc) -> None:
        pass

    def executemany(self, sql: str, rows) -> None:
        for row in rows:
            self.execute(sql, row)

    def execute(self, sql: str, args=()) -> None:
        sql, rows = " ".join(sql.split()), self.conn._begin()
        if sql.startswith("CREATE TABLE"):
            return
        if sql.startswith(("INSERT IGNORE", "INSERT INTO")):
            exclusive = args[0] not in rows or sql.endswith("ON DUPLICATE KEY UPDATE k = k")
            self.conn.lock_row(args[0], "exclusive" if exclusive else "shared")
            rows.setdefault(args[0], ("", datetime(1970, 1, 1)))
        elif sql.startswith("SELECT k, v, expires_at") and sql.endswith("FOR UPDATE"):
            self.result = [(k, *rows[k]) for k in args if k in rows]
            for key, *_ in self.result:
                self.conn.lock_row(key)
        elif sql.startswith("SELECT k, v FROM"):
            *keys, now = args
            self.result = [(k, rows[k][0]) for k in keys if k in rows and rows[k][1] > now]
        elif sql.startswith("UPDATE usage_kv SET v"):
            self.conn.db.updates += 1
            if self.conn.db.updates == self.conn.db.fail_on_update:
                raise OSError("connection lost")
            value, expires, key = args
            self.conn.lock_row(key)
            rows[key] = (value, expires)
        elif re.fullmatch(r"DELETE FROM usage_kv WHERE k = %s", sql):
            self.conn.lock_row(args[0])
            rows.pop(args[0], None)
        elif sql == "SELECT k FROM usage_kv WHERE expires_at <= %s":
            self.result = [(k,) for k, (_, expires) in rows.items() if expires <= args[0]]
        elif sql == "DELETE FROM usage_kv WHERE k = %s AND expires_at <= %s":
            self.conn.lock_row(args[0])
            if args[0] in rows and rows[args[0]][1] <= args[1]:
                del rows[args[0]]
        elif sql.startswith("DELETE FROM usage_kv WHERE expires_at"):  # a range: locked in the expiry index's order
            for key in sorted((k for k, (_, expires) in rows.items() if expires <= args[0]), key=lambda k: rows[k][1]):
                self.conn.lock_row(key)
                del rows[key]
        else:
            raise AssertionError(f"unexpected SQL: {sql}")

    def fetchall(self) -> list:
        return self.result


def db_store(db: FakeDatabase) -> MariaDbUsageStore:
    store = MariaDbUsageStore("db.invalid", 3306, "interview_app", "interview_app", "x")
    store._connect = db.connect
    return store


def test_database_store_reserves_and_settles_both_totals_atomically(clock):
    db = FakeDatabase()
    g = guard(db_store(db), clock)
    reservation = g.reserve(0.06)
    with pytest.raises(BudgetExceededError):
        g.reserve(0.06)  # refused as a whole: neither total changes
    commits = db.commits
    g.settle(reservation, cost=0.01)
    assert db.commits == commits + 1  # both totals in one transaction
    assert g.status() == (pytest.approx(0.01), False, pytest.approx(0.01))


def test_database_failure_during_settlement_changes_neither_total(clock):
    db = FakeDatabase()
    g = guard(db_store(db), clock)
    reservation = g.reserve(0.06)
    db.fail_on_update, db.updates = 2, 0  # the second total's UPDATE fails
    g.settle(reservation, cost=0.01)  # logged; the reservation stays charged (the safe side)
    assert g.status() == (pytest.approx(0.06), False, pytest.approx(0.06))  # rolled back: no half settlement


def test_database_store_settles_over_midnight_on_the_charged_day():
    clock = Clock(datetime(2026, 11, 6, 23, 59, 59, tzinfo=UTC))
    db = FakeDatabase()
    store = db_store(db)
    g = guard(store, clock)
    reservation = g.reserve(0.08)
    clock.now += timedelta(seconds=2)
    g.settle(reservation, cost=0.02)
    assert g.status() == (0, False, 0)
    assert [float(v) for v in store.mget(list(reservation.keys))] == [pytest.approx(0.02)] * 2


def test_database_reservations_from_parallel_requests_never_overshoot(clock):
    db = FakeDatabase()
    g, start, accepted = guard(db_store(db), clock), threading.Barrier(12), []

    def reserve():
        start.wait()
        try:
            accepted.append(g.reserve(0.03))
        except BudgetExceededError:
            pass

    threads = [threading.Thread(target=reserve) for _ in range(12)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(accepted) == 3
    assert g.status()[0] == pytest.approx(0.09)


def test_database_transactions_lock_rows_exclusively_and_in_key_order():
    """Shared-then-exclusive locks deadlocked concurrent requests (also covered on real servers: test_usage_mariadb)."""
    db = FakeDatabase()
    store = db_store(db)
    for _ in range(2):  # rows missing, then existing
        store.add_within([("b", 9), ("a", 9)], 1, 60)
        store.adjust(["b", "a"], 1, 60)
        store.incr("count", 60)
        store.set("flag", "1", 60)
        store.claim("lock", "s:1", 60, "s:")
    store.delete_if_equals("lock", "s:1")
    assert db.lock_errors == []


def test_database_cleanup_deletes_only_expired_rows_in_key_order():
    db = FakeDatabase()
    live = (datetime.now(UTC) + timedelta(days=1)).replace(tzinfo=None)
    db.rows = {"b": ("1", datetime(2020, 1, 1)), "a": ("1", datetime(2020, 1, 2)), "c": ("1", live)}
    store = db_store(db)
    store._last_cleanup = -float("inf")
    assert store.mget(["a", "b", "c"]) == [None, None, "1"]
    assert set(db.rows) == {"c"}
    assert db.lock_errors == []


def test_a_dead_pooled_connection_is_closed_and_replaced():
    db = FakeDatabase()
    store = db_store(db)
    assert store.incr("count", 60) == 1
    old = store._pool.queue[0]
    assert store.incr("count", 60) == 2
    assert list(store._pool.queue) == [old]  # alive: reused
    old.alive = False
    assert store.incr("count", 60) == 3
    assert old.closed and old not in store._pool.queue


def test_a_dead_pooled_connection_refuses_requests_when_the_database_is_down():
    db = FakeDatabase()
    store = db_store(db)
    store.incr("count", 60)
    store._pool.queue[0].alive = False

    def refuse():
        raise OSError("connection refused")

    store._connect = refuse
    with pytest.raises(UsageUnavailableError):
        store.incr("count", 60)


def test_database_sessions_use_read_committed(monkeypatch):
    params = {}
    monkeypatch.setattr("pymysql.connect", lambda **kwargs: params.update(kwargs))
    MariaDbUsageStore("db.invalid", 3306, "interview_app", "interview_app", "x")._connect()
    assert params["init_command"] == "SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED"


# ---------- controller ----------


@pytest.fixture
def controller(store, clock):
    controller = InterviewController(
        {}, generator=FakeGenerator(), detector=FakeDetector(), cv_analyzer=FakeCvAnalyzer(), usage=guard(store, clock)
    )
    controller.update_settings(0, 2, 0, 1, AnswerLength.STANDARD)  # 3 questions
    return controller


def test_refused_step_shows_the_limit_and_resumes_after_a_valid_code(controller):
    controller.detector.error = BudgetExceededError("usage.limit_reached", offer_access_code=True, limit="0.10")
    controller.submit_job_url("https://example.com/job")
    controller.detect_position()
    state = controller.state
    assert state.url_error.key == "usage.limit_reached"
    assert controller.limit_reached and state.offer_access_code

    controller.submit_access_code("nope")
    assert state.access_code_feedback == Message("usage.code_wrong", {"left": LIMITS.max_code_attempts - 1})
    assert controller.limit_reached

    controller.submit_access_code(" open SESAME ")
    assert state.access_code_feedback == Message("usage.code_accepted", {"limit": "1.00"})
    assert not controller.limit_reached
    assert state.url_error is None and state.detection_pending  # the view detects again

    controller.detector.error = None
    controller.detect_position()
    assert state.detected_position is not None


def test_busy_visitor_is_told_at_the_step(controller):
    controller.set_cv_consent(True)
    controller.submit_cv("cv.pdf", b"%PDF")
    with controller.usage.operation():  # e.g. an operation in another tab
        controller.analyze_cv()
    assert controller.state.cv_error.key == "usage.busy"
    assert not controller.limit_reached  # no access code panel for that


def test_a_newer_run_of_the_same_session_is_not_refused(controller, store, clock):
    """Typing a link, then clicking Fetch: Streamlit starts a second run while the first is still detecting."""
    session_store = {}
    first = InterviewController(session_store, detector=FakeDetector(), usage=guard(store, clock))
    second = InterviewController(session_store, detector=FakeDetector(), usage=guard(store, clock))
    other_tab = InterviewController({}, detector=FakeDetector(), usage=guard(store, clock))
    with first.usage.operation(first._session):  # the first run's detection is still running
        other_tab.submit_job_url("https://example.com/job")
        other_tab.detect_position()
        second.submit_job_url("https://example.com/job")
        second.detect_position()
    assert second.state.url_error is None and second.state.detected_position is not None
    assert other_tab.state.url_error.key == "usage.busy"


def test_refused_question_generation_returns_to_start(controller):
    controller.generator.error = BudgetExceededError("usage.limit_reached", offer_access_code=True, limit="0.10")
    assert controller.start("Dev") is False
    controller.load_questions()
    assert controller.state.stage == Stage.START
    assert controller.state.error.key == "usage.limit_reached"


class PartlyFailingEvaluator:
    """Evaluates every answer except those in `failing`; records which questions it was asked about."""

    def __init__(self, failing):
        self.failing = set(failing)
        self.asked = []

    def evaluate_all(self, questions, position, language, profile=None, answer_length=None):
        self.asked.append([q.text for q in questions])
        return InterviewResult([Evaluation(q, None if q.text in self.failing else 8, "c") for q in questions])


def test_evaluate_again_sends_only_the_failed_answers(controller, store, clock):
    evaluator = PartlyFailingEvaluator(failing={"Question 2?"})
    controller.evaluator = evaluator
    assert controller.start("Dev") is False
    controller.load_questions()
    while controller.state.stage == Stage.QUESTION:
        controller.go_next("An answer")
    controller.state.usage_notice = None
    guard(store, clock)._add(0.10)  # the limit was why it failed
    controller.evaluate_answers()
    state = controller.state
    assert [e.score for e in state.result.evaluations] == [8, None, 8]
    assert controller.limit_reached and not state.summary_pending

    controller.submit_access_code("Open Sesame")
    evaluator.failing.clear()
    controller.retry_evaluation()
    assert state.stage == Stage.EVALUATING
    controller.evaluate_answers()
    assert evaluator.asked[-1] == ["Question 2?"]
    assert [e.score for e in state.result.evaluations] == [8, 8, 8]
    assert state.stage == Stage.RESULTS and state.summary_pending


def test_busy_evaluation_keeps_the_answers_for_a_retry(controller):
    controller.evaluator = PartlyFailingEvaluator(failing=())
    controller.start("Dev")
    controller.load_questions()
    while controller.state.stage == Stage.QUESTION:
        controller.go_next("An answer")
    with controller.usage.operation():
        controller.evaluate_answers()
    result = controller.state.result
    assert controller.state.stage == Stage.RESULTS and result.evaluated == []
    assert controller.state.usage_notice.key == "usage.busy"
    controller.retry_evaluation()
    controller.evaluate_answers()
    assert len(controller.state.result.evaluated) == 3
    assert controller.state.usage_notice is None  # a step that worked clears the old notice


# ---------- budget-aware parallel evaluation ----------

EVAL_REPLY = json.dumps({"score": 7, "explanation": "Good."})


class BudgetConnector:
    """Reserves each request's maximum cost on a real guard and settles it to `cost`, as `OpenRouterConnector` does.
    With `hold`, admitted requests stay in flight until `release_after` requests have been refused."""

    def __init__(self, guard, reserve=0.04, cost=0.001, hold=False, release_after=0):
        self.usage, self.reserve, self.cost = guard, reserve, cost
        self.hold = threading.Event()
        if not hold:
            self.hold.set()
        self.release_after = release_after
        self.lock = threading.Lock()
        self.sent: list[str] = []  # the requests actually sent (user prompts)
        self.refusals = self.in_flight = self.peak = 0

    def complete(self, system, user, temperature=1.0, max_tokens=None):
        try:
            reservation = self.usage.reserve(self.reserve)
        except UsageLimitError:
            with self.lock:
                self.refusals += 1
                if self.refusals >= self.release_after:
                    self.hold.set()
            raise
        with self.lock:
            self.sent.append(user)
            self.in_flight += 1
            self.peak = max(self.peak, self.in_flight)
        try:
            assert self.hold.wait(5), "a held request was never released"
            return EVAL_REPLY
        finally:
            with self.lock:
                self.in_flight -= 1
            self.usage.settle(reservation, cost=self.cost)


def _answers(count: int) -> list:
    questions = []
    for n in range(count):
        question = QuestionText(f"Question {n}?")
        question.set_answer(f"Answer number {n}")
        questions.append(question)
    return questions


def test_evaluations_refused_by_in_flight_reservations_wait_and_are_all_evaluated(store, clock):
    g = guard(store, clock)  # $0.10: two $0.04 reservations fit at a time, though each costs only $0.001
    first_wave_refused = AnswerEvaluator.MAX_WORKERS - 2  # refused while the first 2 are in flight
    connector = BudgetConnector(g, hold=True, release_after=first_wave_refused)
    result = AnswerEvaluator(connector=connector).evaluate_all(_answers(6), Position("Dev"))
    assert [e.score for e in result.evaluations] == [7] * 6
    assert sorted(connector.sent) == sorted(set(connector.sent)) and len(connector.sent) == 6  # each sent once
    assert connector.peak <= 2  # never more in flight than the budget carries
    assert g.status()[0] == pytest.approx(6 * 0.001)  # every reservation settled to the actual cost


def test_a_final_refusal_keeps_the_evaluations_made_and_names_the_limit(store, clock):
    g = guard(store, clock)
    connector = BudgetConnector(g, reserve=0.04, cost=0.04)  # actual cost = reservation: only two fit today
    questions = _answers(4)
    with pytest.raises(EvaluationRefusedError) as info:
        AnswerEvaluator(connector=connector).evaluate_all(questions, Position("Dev"))
    evaluations = info.value.result.evaluations
    assert [e.question for e in evaluations] == questions  # in order, one per answer
    assert sorted(e.score is not None for e in evaluations) == [False, False, True, True]
    refused = [e for e in evaluations if e.score is None]
    assert all("spending limit" in e.comment for e in refused)
    assert len(connector.sent) == 2  # refused requests were never sent
    assert info.value.message.key == "usage.limit_reached" and info.value.offer_access_code


def test_nothing_in_flight_means_no_waiting(store, clock):
    g = guard(store, clock)
    g._add(0.08)  # less than one reservation left
    connector = BudgetConnector(g)
    evaluator = AnswerEvaluator(connector=connector)
    with pytest.raises(EvaluationRefusedError) as info:
        evaluator.evaluate_all(_answers(5), Position("Dev"))
    assert info.value.result.evaluated == [] and connector.sent == []
    assert connector.refusals <= 5 * (evaluator.MAX_DEFERRALS + 1)  # bounded: no endless retrying


def test_refused_answers_stop_waiting_after_the_deadline(store, clock):
    g = guard(store, clock)
    connector = BudgetConnector(g, hold=True, release_after=AnswerEvaluator.MAX_WORKERS - 2)  # 2 in flight
    evaluator = AnswerEvaluator(connector=connector, clock=lambda: 0.0)
    evaluator.MAX_WAIT = 0  # the deadline has passed at once: the first refusal is final
    with pytest.raises(EvaluationRefusedError) as info:
        evaluator.evaluate_all(_answers(6), Position("Dev"))
    assert len(info.value.result.evaluated) == len(connector.sent) == 2  # the requests in flight still finished


def test_waiting_never_adds_an_attempt():
    class Scripted:
        def __init__(self, *outcomes):
            self.outcomes, self.calls = list(outcomes), 0

        def complete(self, system, user, temperature=1.0, max_tokens=None):
            self.calls += 1
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    limit = BudgetExceededError("usage.limit_reached", offer_access_code=True, limit="0.10")
    question = _answers(1)[0]
    evaluator = AnswerEvaluator(connector=Scripted(RuntimeError("timeout"), limit))
    with pytest.raises(_Refused) as info:  # the first attempt was sent and failed, the second refused unsent
        evaluator._evaluate(question, Position("Dev"), Language.ENGLISH, None, AnswerLength.STANDARD, 2)
    assert info.value.attempts == 1
    evaluator.connector = Scripted(RuntimeError("timeout again"), EVAL_REPLY)
    evaluation = evaluator._evaluate(question, Position("Dev"), Language.ENGLISH, None, AnswerLength.STANDARD, 1)
    assert evaluation.score is None and evaluator.connector.calls == 1  # resumed with the one attempt left
    evaluator.connector = Scripted(limit)
    with pytest.raises(BudgetExceededError):  # a single evaluation reports the limit instead of "failed"
        evaluator.evaluate(question, Position("Dev"))


class RefusingEvaluator:
    """Evaluates the first and last answers; the limit refuses the others (`EvaluationRefusedError`)."""

    def __init__(self):
        self.asked = []
        self.refuse = True

    def evaluate_all(self, questions, position, language, profile=None, answer_length=None):
        self.asked.append([q.text for q in questions])
        if not self.refuse:
            return InterviewResult([Evaluation(q, 8, "c") for q in questions])
        last = len(questions) - 1
        result = InterviewResult(
            [Evaluation(q, 8 if i in (0, last) else None, "refused") for i, q in enumerate(questions)]
        )
        raise EvaluationRefusedError(BudgetExceededError("usage.limit_reached", True, limit="0.10"), result)


def test_controller_keeps_evaluations_made_before_a_final_refusal(controller):
    evaluator = RefusingEvaluator()
    controller.evaluator = evaluator
    controller.start("Dev")
    controller.load_questions()
    while controller.state.stage == Stage.QUESTION:
        controller.go_next("An answer")
    controller.evaluate_answers()
    state = controller.state
    assert [e.score for e in state.result.evaluations] == [8, None, 8]
    assert state.usage_notice.key == "usage.limit_reached" and state.offer_access_code
    assert not state.summary_pending

    controller.submit_access_code("Open Sesame")
    evaluator.refuse = False
    controller.retry_evaluation()
    controller.evaluate_answers()
    assert evaluator.asked[-1] == ["Question 2?"]  # only the refused answer is sent again
    assert [e.score for e in state.result.evaluations] == [8, 8, 8]
