"""Daily spending limits: accounting, UTC reset, access code, operation lock, the SQLite store and the wiring.

The guard tests run against both stores: the in-memory test store and the real SQLite store (a fresh file each)."""

import json
import re
import sqlite3
import threading
from datetime import datetime, timedelta, timezone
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
from interview.models import AnswerLength, Evaluation, InterviewResult, Language, LlmModel, Position, QuestionText
from interview.services import AnswerEvaluator, OpenRouterConnector
from interview.services.evaluator import _Refused
from interview.services.openrouter import response_cost
from interview.services.usage_guard import AccessCodeResult, Reservation, UsageGuard, UsageLimits
from interview.services.usage_store import MemoryUsageStore, SqliteUsageStore, default_usage_store
from tests.conftest import FakeCvAnalyzer, FakeDetector, FakeGenerator

LIMITS = UsageLimits(access_code="Open Sesame", hash_salt="pepper")
NOON = datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc)


class Clock:
    def __init__(self, now: datetime = NOON):
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture(params=["memory", "sqlite"])
def store(request, tmp_path):
    return MemoryUsageStore() if request.param == "memory" else SqliteUsageStore(tmp_path / "usage.sqlite3")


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


def test_a_request_dearer_than_its_reservation_is_still_charged_in_full(store, clock):
    g = guard(store, clock)  # e.g. a prompt longer in tokens than estimated
    g.settle(g.reserve(0.01), cost=0.12)
    assert g.status()[0] == pytest.approx(0.12)
    with pytest.raises(BudgetExceededError):
        g.reserve(0.01)


def test_unknown_cost_keeps_the_reservation_and_at_least_the_unknown_cost(store, clock):
    g = guard(store, clock)
    g.settle(g.reserve(0.02), cost=None)  # reservation above the unknown cost: it stays charged
    g.settle(g.reserve(0.002), cost=-1)  # below it: charged as the unknown cost, as before
    assert g.status()[0] == pytest.approx(0.02 + LIMITS.unknown_cost)


def _status_error(status: int) -> openai.APIStatusError:
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    return openai.APIStatusError("error", response=httpx.Response(status, request=request), body=None)


def test_failed_requests_are_charged_only_when_the_cost_is_unknown(store, clock):
    g = guard(store, clock)
    g.settle(g.reserve(LIMITS.unknown_cost), error=_status_error(400))  # refused by OpenRouter: not billed
    g.settle(g.reserve(LIMITS.unknown_cost), error=_status_error(404))
    g.settle(g.reserve(LIMITS.unknown_cost), error=BudgetExceededError("usage.limit_reached"))  # never sent
    assert g.status()[0] == pytest.approx(0)
    g.settle(g.reserve(LIMITS.unknown_cost), error=_status_error(502))  # may have been processed
    g.settle(
        g.reserve(LIMITS.unknown_cost),
        error=openai.APITimeoutError(request=httpx.Request("POST", "https://openrouter.ai")),
    )
    assert g.status()[0] == pytest.approx(2 * LIMITS.unknown_cost)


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
    clock = Clock(datetime(2026, 11, 6, 23, 59, 59, tzinfo=timezone.utc))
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
    clock = Clock(datetime(2026, 11, 6, 23, 59, 59, tzinfo=timezone.utc))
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


def _reserve_in_parallel(g: UsageGuard, count: int, amount: float) -> list:
    start, accepted = threading.Barrier(count), []

    def reserve():
        start.wait()
        try:
            accepted.append(g.reserve(amount))
        except BudgetExceededError:
            pass

    threads = [threading.Thread(target=reserve) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return accepted


def test_parallel_reservations_never_overshoot_the_limit(store, clock):
    g = guard(store, clock)
    assert len(_reserve_in_parallel(g, 20, 0.03)) == 3  # 3 x $0.03 fit into $0.10, a fourth would not
    assert g.status()[0] == pytest.approx(0.09)


def test_the_day_is_utc_whatever_the_local_time_zone(store):
    late_in_new_york = datetime(2026, 11, 6, 23, 30, tzinfo=timezone(timedelta(hours=-5)))  # 04:30 UTC on the 7th
    clock = Clock(late_in_new_york)
    g = guard(store, clock)
    assert g._key("spent").startswith("usage:2026-11-07:")
    assert 0 < g._ttl() <= 24 * 3600 + 3600


def test_no_ip_or_interview_content_is_stored(clock):
    store = MemoryUsageStore()  # the SQLite file: test_the_database_holds_no_ip_and_no_content
    g = guard(store, clock, ip="203.0.113.7")
    g._add(0.01)
    g.unlock("wrong")
    assert all("203.0.113.7" not in key for key in store._data)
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
    _connector(g, SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="x"))]))[0].complete(
        "s", "u"
    )
    assert g.status()[0] == pytest.approx(LIMITS.unknown_cost)
    with pytest.raises(openai.APIStatusError):
        _connector(g, error=_status_error(503))[0].complete("s", "u")
    assert g.status()[0] == pytest.approx(2 * LIMITS.unknown_cost)
    with pytest.raises(openai.APIStatusError):
        _connector(g, error=_status_error(400))[0].complete("s", "u")  # refused: its reservation is released
    assert g.status()[0] == pytest.approx(2 * LIMITS.unknown_cost)


def test_connector_reserves_the_most_a_request_can_cost(store, clock):
    g = guard(store, clock)
    connector, calls = _connector(g, _reply(0.0001))
    in_flight = []
    create = connector.client.chat.completions.create
    connector.client.chat.completions.create = lambda **kw: (in_flight.append(g.status()[0]), create(**kw))[1]
    connector.complete("system " * 50, "user " * 100, max_tokens=900)
    worst_case = connector.max_cost("system " * 50, "user " * 100, 900)
    assert in_flight == [pytest.approx(worst_case)]  # reserved while the request runs
    assert g.status()[0] == pytest.approx(0.0001)  # then settled to the actual cost


def test_requests_time_out_after_90_seconds_like_main(monkeypatch):
    from interview.services import openrouter

    assert OpenRouterConnector.TIMEOUT == 90
    assert OpenRouterConnector(api_key="test-key").client.timeout == 90  # no network: the client is only built
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "45")
    assert openrouter._env_int("LLM_TIMEOUT_SECONDS", 90) == 45
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "soon")
    assert openrouter._env_int("LLM_TIMEOUT_SECONDS", 90) == 90


def _sdk_connector(g, handler):
    """A connector whose real OpenAI client sends through `handler` (an httpx mock): counts actual HTTP attempts."""
    connector = OpenRouterConnector(api_key="test-key")
    connector.usage = g
    connector.client._client = httpx.Client(transport=httpx.MockTransport(handler))
    return connector


def test_the_sdk_never_retries_on_its_own():
    assert OpenRouterConnector(api_key="test-key").client.max_retries == 0


@pytest.mark.parametrize("status", [429, 500, 503])
def test_a_failed_request_is_sent_once_and_charged_once(store, clock, status):
    g = guard(store, clock)
    attempts = []

    def handler(request):
        attempts.append(request)
        return httpx.Response(status, json={"error": {"message": "unavailable"}}, headers={"retry-after": "0"})

    with pytest.raises(openai.APIStatusError):
        _sdk_connector(g, handler).complete("s", "u", max_tokens=500)
    assert len(attempts) == 1  # the SDK default would have sent it 3 times under one reservation
    worst_case = max(OpenRouterConnector(api_key="test-key").max_cost("s", "u", 500), LIMITS.unknown_cost)
    assert g.status()[0] == pytest.approx(worst_case if status >= 500 else 0.0)  # 429: refused, not billed


def test_a_lost_connection_is_not_retried_and_keeps_its_reservation(store, clock):
    g = guard(store, clock)
    attempts = []

    def handler(request):
        attempts.append(request)
        raise httpx.ConnectError("connection reset", request=request)

    connector = _sdk_connector(g, handler)
    with pytest.raises(openai.APIConnectionError):
        connector.complete("s", "u", max_tokens=500)
    assert len(attempts) == 1
    assert g.status()[0] == pytest.approx(max(connector.max_cost("s", "u", 500), LIMITS.unknown_cost))


def test_a_successful_request_through_the_sdk_is_charged_its_reported_cost(store, clock):
    g = guard(store, clock)
    reply = {
        "id": "x",
        "object": "chat.completion",
        "created": 0,
        "model": "m",
        "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "hi"}}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2, "cost": 0.0003},
    }
    attempts = []

    def handler(request):
        attempts.append(json.loads(request.content))
        return httpx.Response(200, json=reply)

    assert _sdk_connector(g, handler).complete("s", "u", max_tokens=500) == "hi"
    assert len(attempts) == 1 and attempts[0]["max_tokens"] == 500
    assert g.status()[0] == pytest.approx(0.0003)


def test_connector_caps_the_reply_and_the_price(store, clock):
    connector, calls = _connector(guard(store, clock), _reply(0.001))
    connector.complete("s", "u", max_tokens=700)
    connector.complete("s", "u")
    assert [call["max_tokens"] for call in calls] == [700, OpenRouterConnector.DEFAULT_MAX_TOKENS]
    assert calls[0]["extra_body"] == {"provider": {"max_price": {"prompt": 0.10, "completion": 0.50}}}


@pytest.mark.parametrize("model", list(LlmModel))
def test_the_cost_estimate_follows_the_chosen_model(model):
    connector = OpenRouterConnector(model=model.value, api_key="test-key")
    prompt_price, completion_price = model.price
    assert connector.price() == model.price
    assert connector.max_cost("x" * 1_000, "y" * 1_000, 2_000) == pytest.approx(
        (1_100 * prompt_price + 2_000 * completion_price) / 1_000_000  # 2 characters per token, plus 100
    )
    assert connector._extra_body()["provider"]["max_price"] == {"prompt": prompt_price, "completion": completion_price}


def test_every_model_has_a_price_and_unknown_models_are_estimated_at_the_dearest():
    assert all(p > 0 and c > 0 for p, c in (model.price for model in LlmModel))
    connector = OpenRouterConnector(model="some/other-model", api_key="test-key")
    assert connector.price() == (max(m.price[0] for m in LlmModel), max(m.price[1] for m in LlmModel))
    assert LlmModel.CLAUDE.price == (2.00, 10.00)  # the dearest: Claude Sonnet 5.5


def test_a_request_that_could_exceed_the_budget_is_refused_before_it_is_sent(store, clock):
    g = guard(store, clock)
    connector, calls = _connector(g, _reply(0.001))
    connector.model = LlmModel.CLAUDE.value
    with pytest.raises(BudgetExceededError):
        connector.complete("s", "u", max_tokens=16_000)  # up to $0.16 > $0.10
    assert calls == [] and g.status()[0] == 0
    connector.complete("s", "u", max_tokens=1_500)  # up to $0.015: fits
    assert len(calls) == 1


def test_connector_settles_on_the_counters_it_reserved(store):
    clock = Clock(datetime(2026, 11, 6, 23, 59, 59, tzinfo=timezone.utc))
    g = guard(store, clock)
    connector, _ = _connector(g, _reply(0.004))
    connector.client.chat.completions.create = _advancing(clock, connector.client.chat.completions.create)
    connector.complete("s", "u")
    assert g.status() == (0, False, 0)  # nothing booked on the new day
    clock.now -= timedelta(seconds=2)
    assert g.status()[0] == pytest.approx(0.004)


def _advancing(clock: Clock, create):
    """The request takes two seconds: it starts before 00:00 UTC and its reply arrives after."""

    def call(**kwargs):
        clock.now += timedelta(seconds=2)
        return create(**kwargs)

    return call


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


# ---------- SQLite store ----------


def test_the_database_and_its_schema_are_created_on_first_use(tmp_path, clock):
    path = tmp_path / "new" / "dir" / "usage.sqlite3"
    store = SqliteUsageStore(path)
    assert not path.exists()  # nothing happens before the first operation
    g = guard(store, clock)
    g.settle(g.reserve(0.04), cost=0.01)
    assert path.exists() and g.status()[0] == pytest.approx(0.01)
    with sqlite3.connect(path) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'index')")}
    assert {"usage", "usage_expires_at"} <= tables
    assert guard(SqliteUsageStore(path), clock).status()[0] == pytest.approx(0.01)  # a new process: same totals


def test_the_app_uses_the_configured_database(tmp_path, monkeypatch):
    monkeypatch.setenv("USAGE_DB_PATH", str(tmp_path / "configured.sqlite3"))
    store = default_usage_store()
    assert isinstance(store, SqliteUsageStore) and store.path == tmp_path / "configured.sqlite3"


def test_the_whole_guard_runs_on_sqlite(tmp_path, clock):
    store = SqliteUsageStore(tmp_path / "usage.sqlite3")
    g = guard(store, clock)
    g.settle(g.reserve(0.06), cost=0.06)
    with pytest.raises(BudgetExceededError):
        g.reserve(0.05)  # refused as a whole: neither total changes
    assert g.status() == (pytest.approx(0.06), False, pytest.approx(0.06))
    assert g.unlock("wrong")[0] == AccessCodeResult.WRONG
    assert g.unlock("OPEN SESAME")[0] == AccessCodeResult.ACCEPTED
    g.reserve(0.05)  # the elevated limit
    with g.operation("session-a"):
        with g.operation("session-a"):  # a newer run of the same session takes over
            with pytest.raises(BusyError), g.operation("session-b"):
                pass
    with sqlite3.connect(store.path) as conn:
        assert conn.execute("SELECT COUNT(*) FROM usage WHERE key LIKE 'usage:lock:%'").fetchone()[0] == 0


def test_access_code_attempts_are_limited_on_sqlite(tmp_path, clock):
    g = guard(SqliteUsageStore(tmp_path / "usage.sqlite3"), clock)
    results = [g.unlock("nope")[0] for _ in range(LIMITS.max_code_attempts)]
    assert results[-1] == AccessCodeResult.LOCKED and results[:-1] == [AccessCodeResult.WRONG] * (len(results) - 1)
    assert g.unlock("Open Sesame") == (AccessCodeResult.LOCKED, 0)  # even the right code, for the rest of the day


def _threads(count, target):
    start = threading.Barrier(count)

    def run():
        start.wait()
        target()

    threads = [threading.Thread(target=run) for _ in range(count)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


def test_parallel_reservations_on_one_file_never_overshoot(tmp_path, clock):
    """Each thread its own store object, as separate processes would have: only the file is shared."""
    path, accepted, errors = tmp_path / "usage.sqlite3", [], []

    def reserve():
        g = guard(SqliteUsageStore(path), clock)
        try:
            accepted.append(g.reserve(0.03))
        except BudgetExceededError:
            pass
        except Exception as exc:  # noqa: BLE001 — reported below
            errors.append(exc)

    _threads(16, reserve)
    assert errors == [] and len(accepted) == 3  # 3 x $0.03 fit into $0.10
    assert guard(SqliteUsageStore(path), clock).status()[0] == pytest.approx(0.09)


def test_parallel_settlements_and_access_codes_are_not_lost(tmp_path, clock):
    store = SqliteUsageStore(tmp_path / "usage.sqlite3")
    g = guard(store, clock, limits=UsageLimits(daily=10.0, service=10.0, access_code="x", hash_salt="pepper"))
    reservations = [g.reserve(0.10) for _ in range(20)]
    pending = list(reservations)
    lock = threading.Lock()

    def settle():
        with lock:
            reservation = pending.pop()
        g.settle(reservation, cost=0.01)

    _threads(20, settle)
    assert g.status()[0] == pytest.approx(0.20)  # every settlement counted, none overwritten
    _threads(8, lambda: g.unlock("wrong"))
    assert int(store.mget([g._key("failed_codes")])[0]) == 8


def test_a_failing_write_rolls_back_the_whole_reservation(tmp_path, clock):
    store = SqliteUsageStore(tmp_path / "usage.sqlite3")
    g = guard(store, clock)
    g.settle(g.reserve(0.02), cost=0.02)  # both totals at $0.02
    visitor_key, service_key = g._key("spent"), g._key("spent", g.SERVICE)
    with sqlite3.connect(store.path) as conn:  # make the second of the two writes fail inside the transaction
        conn.execute(
            "CREATE TRIGGER fail_service BEFORE UPDATE ON usage WHEN NEW.key = ? "
            "BEGIN SELECT RAISE(ABORT, 'disk full'); END".replace("?", "'" + service_key + "'")
        )
    with pytest.raises(UsageUnavailableError):
        g.reserve(0.03)
    with pytest.raises(UsageUnavailableError):
        store.adjust([visitor_key, service_key], 0.5, 60)
    assert [float(v) for v in store.mget([visitor_key, service_key])] == [0.02, 0.02]  # the first write was undone


def test_a_busy_database_refuses_instead_of_waiting_forever(tmp_path, clock):
    store = SqliteUsageStore(tmp_path / "usage.sqlite3")
    store.TIMEOUT = 0.2
    g = guard(store, clock)
    g.status()  # creates the database
    blocker = sqlite3.connect(store.path, isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")  # another writer holds the database
    try:
        with pytest.raises(UsageUnavailableError):
            g.reserve(0.01)
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
    g.reserve(0.01)  # free again


def test_an_unusable_database_fails_closed(tmp_path, clock):
    blocked = tmp_path / "a-file"
    blocked.write_text("not a directory")
    g = guard(SqliteUsageStore(blocked / "usage.sqlite3"), clock)  # its directory can't be created
    with pytest.raises(UsageUnavailableError):
        g.check()
    with pytest.raises(UsageUnavailableError):
        g.reserve(LIMITS.unknown_cost)  # nothing is sent without a reservation
    with pytest.raises(UsageUnavailableError), g.operation():
        pass
    reservation = Reservation(0.01, (g._key("spent"), g._key("spent", g.SERVICE)), clock.now + timedelta(hours=1))
    g.settle(reservation, cost=0.005)  # a paid reply is still returned: the failure is logged
    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"this is not a database" * 100)
    with pytest.raises(UsageUnavailableError):
        guard(SqliteUsageStore(corrupt), clock).reserve(0.01)


def test_expired_rows_are_ignored_and_cleaned_up(tmp_path):
    now = [1_000_000.0]
    store = SqliteUsageStore(tmp_path / "usage.sqlite3", clock=lambda: now[0])
    store.adjust(["usage:2026-11-06:spent:old"], 0.5, 60)
    store.set("usage:lock:old", "token", 60)
    now[0] += 61
    assert store.mget(["usage:2026-11-06:spent:old", "usage:lock:old"]) == [None, None]  # expired: gone at once
    assert store.set("usage:lock:old", "new", 60, only_if_absent=True)  # an expired lock can be taken
    now[0] += SqliteUsageStore.CLEANUP_INTERVAL + 61
    store.adjust(["usage:2026-11-07:spent:new"], 0.1, 3600)  # a write triggers the cleanup
    with sqlite3.connect(store.path) as conn:
        assert [row[0] for row in conn.execute("SELECT key FROM usage")] == ["usage:2026-11-07:spent:new"]


def test_the_database_holds_no_ip_and_no_content(tmp_path, clock):
    store = SqliteUsageStore(tmp_path / "usage.sqlite3")
    g = guard(store, clock, ip="203.0.113.7")
    g.settle(g.reserve(0.02), cost=0.01)
    g.unlock("wrong code")
    with g.operation("session-a"):
        pass
    with sqlite3.connect(store.path) as conn:
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        rows = conn.execute("SELECT key, value FROM usage").fetchall()
    assert rows and all(
        re.fullmatch(r"usage:(\d{4}-\d{2}-\d{2}:\w+|lock):[0-9a-f]{32}|usage:\d{4}-\d{2}-\d{2}:spent:all", key)
        for key, _ in rows
    )
    raw = b"".join(p.read_bytes() for p in tmp_path.iterdir())
    assert b"203.0.113.7" not in raw and b"wrong code" not in raw


def test_parallel_evaluations_wait_for_settlements_on_sqlite(tmp_path, clock):
    g = guard(SqliteUsageStore(tmp_path / "usage.sqlite3"), clock)
    connector = BudgetConnector(g, hold=True, release_after=AnswerEvaluator.MAX_WORKERS - 2)
    result = AnswerEvaluator(connector=connector).evaluate_all(_answers(6), Position("Dev"))
    assert [e.score for e in result.evaluations] == [7] * 6 and len(connector.sent) == 6
    assert g.status()[0] == pytest.approx(6 * 0.001)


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
