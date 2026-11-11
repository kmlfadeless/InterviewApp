"""Daily spending limits: accounting, UTC reset, access code, operation lock, the Upstash store and the wiring."""

import json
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
    ServiceBudgetExceededError,
    UsageUnavailableError,
)
from interview.i18n import Message
from interview.models import AnswerLength, Evaluation, InterviewResult
from interview.services import OpenRouterConnector
from interview.services.openrouter import response_cost
from interview.services.usage_guard import AccessCodeResult, UsageGuard, UsageLimits
from interview.services.usage_store import MemoryUsageStore, UpstashUsageStore
from tests.conftest import FakeCvAnalyzer, FakeDetector, FakeGenerator

LIMITS = UsageLimits(access_code="Open Sesame", hash_salt="pepper")
NOON = datetime(2026, 11, 6, 12, 0, tzinfo=timezone.utc)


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
    g.record(0.06)
    g.check()  # $0.06 < $0.10
    g.record(0.04)  # reaches $0.10 exactly
    with pytest.raises(BudgetExceededError) as info:
        g.check()
    assert info.value.message == Message("usage.limit_reached", {"limit": "0.10"})
    assert info.value.offer_access_code


def test_a_request_may_overshoot_but_the_next_one_is_refused(store, clock):
    g = guard(store, clock)
    g.record(0.09)
    g.check()  # still below: allowed, no cost prediction
    g.record(0.05)
    assert g.status()[0] == pytest.approx(0.14)
    with pytest.raises(BudgetExceededError):
        g.check()


def test_unknown_cost_is_charged_not_ignored(store, clock):
    g = guard(store, clock)
    g.record(None)
    g.record(-1)
    assert g.status()[0] == pytest.approx(2 * LIMITS.unknown_cost)


def _status_error(status: int) -> openai.APIStatusError:
    request = httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions")
    return openai.APIStatusError("error", response=httpx.Response(status, request=request), body=None)


def test_failed_requests_are_charged_only_when_the_cost_is_unknown(store, clock):
    g = guard(store, clock)
    g.record_failure(_status_error(400))  # refused by OpenRouter: not billed
    g.record_failure(_status_error(404))
    g.record_failure(BudgetExceededError("usage.limit_reached"))  # never sent
    assert g.status()[0] == 0
    g.record_failure(_status_error(502))  # may have been processed
    g.record_failure(openai.APITimeoutError(request=httpx.Request("POST", "https://openrouter.ai")))
    assert g.status()[0] == pytest.approx(2 * LIMITS.unknown_cost)


def test_visitors_have_separate_budgets_and_unknown_ips_share_one(store, clock):
    guard(store, clock, ip="203.0.113.7").record(0.10)
    guard(store, clock, ip="198.51.100.1").check()
    guard(store, clock, ip=None).record(0.10)
    with pytest.raises(BudgetExceededError):
        guard(store, clock, ip=None).check()


def test_the_app_wide_cap_stops_everyone(store, clock):
    limits = UsageLimits(service=0.15, access_code="x")
    guard(store, clock, ip="a", limits=limits).record(0.08)
    guard(store, clock, ip="b", limits=limits).record(0.08)
    with pytest.raises(ServiceBudgetExceededError) as info:
        guard(store, clock, ip="c", limits=limits).check()
    assert not info.value.offer_access_code  # an access code can't help


def test_spending_resets_at_utc_midnight(store):
    clock = Clock(datetime(2026, 11, 6, 23, 59, 59, tzinfo=timezone.utc))
    g = guard(store, clock)
    g.record(0.10)
    assert g.unlock("open sesame")[0] == AccessCodeResult.ACCEPTED
    g.record(1.00)
    with pytest.raises(BudgetExceededError):
        g.check()
    clock.now += timedelta(seconds=1)  # 00:00:00 UTC
    g.check()
    assert g.status() == (0, False, 0)  # the access code was for that day only


def test_the_day_is_utc_whatever_the_local_time_zone(store):
    late_in_new_york = datetime(2026, 11, 6, 23, 30, tzinfo=timezone(timedelta(hours=-5)))  # 04:30 UTC on the 7th
    clock = Clock(late_in_new_york)
    g = guard(store, clock)
    assert g._key("spent").startswith("usage:2026-11-07:")
    assert 0 < g._ttl() <= 24 * 3600 + 3600


def test_no_ip_or_interview_content_is_stored(store, clock):
    g = guard(store, clock, ip="203.0.113.7")
    g.record(0.01)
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
    g.record(0.10)
    g.unlock("Open Sesame")
    g.record(0.85)  # $0.95 in total
    g.check()
    g.record(0.05)  # $1.00 in total, not $1.10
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
    g.record(0.10)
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
    g.record(0.10)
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


# ---------- Upstash store ----------


class FakeUpstash:
    """httpx transport that runs the few Redis commands we use against a dict."""

    def __init__(self, fail: bool = False):
        self.data: dict[str, str] = {}
        self.commands: list[list[str]] = []
        self.fail = fail

    def __call__(self, request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/pipeline" and request.headers["Authorization"] == "Bearer token"
        if self.fail:
            return httpx.Response(500, json={"error": "down"})
        return httpx.Response(200, json=[{"result": self._run(cmd)} for cmd in json.loads(request.content)])

    def _run(self, cmd):
        self.commands.append(cmd)
        name, args = cmd[0], cmd[1:]
        if name == "MGET":
            return [self.data.get(k) for k in args]
        if name == "INCRBYFLOAT":
            self.data[args[0]] = repr(float(self.data.get(args[0], 0)) + float(args[1]))
            return self.data[args[0]]
        if name == "INCR":
            self.data[args[0]] = str(int(self.data.get(args[0], 0)) + 1)
            return int(self.data[args[0]])
        if name == "EXPIRE":
            return 1
        if name == "SET":
            if "NX" in args and args[0] in self.data:
                return None
            self.data[args[0]] = args[1]
            return "OK"
        if name == "EVAL":
            key, value = args[2], args[3]
            if self.data.get(key) == value:
                del self.data[key]
                return 1
            return 0
        raise AssertionError(name)


def test_upstash_store_runs_the_guard(clock):
    upstash = FakeUpstash()
    store = UpstashUsageStore("https://example.upstash.io/", "token", transport=httpx.MockTransport(upstash))
    g = guard(store, clock)
    g.record(0.06)
    g.record(0.05)
    with pytest.raises(BudgetExceededError):
        g.check()
    assert g.unlock("OPEN SESAME")[0] == AccessCodeResult.ACCEPTED
    g.check()
    with g.operation():
        with pytest.raises(BusyError), g.operation():
            pass
    assert not any(k.startswith("usage:lock:") for k in upstash.data)
    assert ["EXPIRE", g._key("spent"), str(g._ttl())] in upstash.commands


def test_upstash_failure_refuses_requests(clock):
    store = UpstashUsageStore("https://example.upstash.io", "token", transport=httpx.MockTransport(FakeUpstash(True)))
    g = guard(store, clock)
    with pytest.raises(UsageUnavailableError):
        g.check()
    g.record(0.01)  # a paid reply is still returned: the failure is logged, the next check refuses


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
    controller.submit_cv("cv.pdf", b"%PDF")
    with controller.usage.operation():  # e.g. an operation in another tab
        controller.analyze_cv()
    assert controller.state.cv_error.key == "usage.busy"
    assert not controller.limit_reached  # no access code panel for that


class SlowGenerator(FakeGenerator):
    """Blocks inside `generate` until `release` is set, like a slow LLM call."""

    def __init__(self):
        super().__init__()
        self.inside, self.release = threading.Event(), threading.Event()

    def generate(self, *args, **kwargs):
        self.inside.set()
        assert self.release.wait(5)
        return super().generate(*args, **kwargs)


def test_rerun_of_the_same_session_waits_for_its_running_step(controller):
    """Streamlit's fast reruns start a new run of the session while the old one is still in its LLM call: the new
    run must wait for the result instead of being told another AI step is running (or making the call twice)."""
    controller.generator = SlowGenerator()
    controller.start("Dev")
    first = threading.Thread(target=controller.load_questions)
    first.start()
    assert controller.generator.inside.wait(5)
    assert controller.ai_step_running

    # The new run (same session store) reaches the same step while the first one is still generating.
    rerun = InterviewController(controller._store, generator=controller.generator, usage=controller.usage)
    second = threading.Thread(target=rerun.load_questions)
    second.start()
    second.join(0.2)
    assert second.is_alive()  # waiting, not refused
    controller.generator.release.set()
    first.join(5)
    second.join(5)

    assert len(controller.generator.calls) == 1
    assert controller.state.stage == Stage.QUESTION and controller.state.error is None
    assert not controller.ai_step_running


class StoppedRun(Exception):
    """Stands in for Streamlit's `StopException`."""


class SessionStore(dict):
    """`st.session_state` as a stopped run sees it: once a newer run of the session has started (fast reruns), every
    access raises."""

    stopped = False

    def __getitem__(self, key):
        if self.stopped:
            raise StoppedRun
        return super().__getitem__(key)

    def __setitem__(self, key, value):
        if self.stopped:
            raise StoppedRun
        super().__setitem__(key, value)


class SlowCvAnalyzer(FakeCvAnalyzer):
    """Blocks inside `analyze` until `release` is set, like a slow LLM call."""

    def __init__(self):
        super().__init__()
        self.inside, self.release = threading.Event(), threading.Event()

    def analyze(self, *args, **kwargs):
        self.inside.set()
        assert self.release.wait(5)
        return super().analyze(*args, **kwargs)


def test_step_of_a_stopped_run_still_stores_its_result_and_releases_the_lock(store, clock):
    """The user types while the CV is analysed: Streamlit starts a new run and stops the old one, whose session state
    access raises from then on. The old run must still store the profile and release the lock — else the new run
    waits behind "Finishing the previous step…" for good."""
    session = SessionStore()
    analyzer = SlowCvAnalyzer()
    old_run = InterviewController(session, cv_analyzer=analyzer, usage=guard(store, clock))
    old_run.submit_cv("cv.pdf", b"%PDF")
    errors = []

    def analyze():
        try:
            old_run.analyze_cv()
        except StoppedRun as exc:  # Streamlit ends the stopped run with it; nothing else may go wrong
            errors.append(exc)

    thread = threading.Thread(target=analyze)
    thread.start()
    assert analyzer.inside.wait(5)
    new_run = InterviewController(session, cv_analyzer=analyzer, usage=guard(store, clock))
    assert new_run.ai_step_running
    session.stopped = True  # the newer run has started: the old one may no longer touch the session state
    analyzer.release.set()
    thread.join(5)

    session.stopped = False
    assert not errors
    assert not new_run.ai_step_running  # the waiting run can go on
    assert new_run.state.candidate_profile is not None  # and finds the result it waited for


def test_restart_replaces_the_state_the_controller_works_on():
    controller = InterviewController({})
    controller.state.job_url = "https://example.com/job"
    controller.restart()
    assert controller.state.job_url == "" and controller.state is controller._store[InterviewController.STATE_KEY]


def test_another_session_with_the_same_ip_is_still_refused(controller, store, clock):
    other_tab = InterviewController({}, cv_analyzer=FakeCvAnalyzer(), usage=guard(store, clock))
    other_tab.submit_cv("cv.pdf", b"%PDF")
    with controller._ai_operation():
        other_tab.analyze_cv()
    assert other_tab.state.cv_error.key == "usage.busy"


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
    guard(store, clock).record(0.10)  # the limit was why it failed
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
