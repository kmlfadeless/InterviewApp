"""The bot check (Cloudflare Turnstile): server-side token verification, enforcement before every AI step, the
start page. Siteverify is always an `httpx.MockTransport` here: no test reaches Cloudflare."""

import json
import logging
from pathlib import Path
from urllib.parse import parse_qs

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from interview.controllers import InterviewController, Stage
from interview.services.turnstile import (
    DEFAULT_HOSTNAMES,
    DEFAULT_SITE_KEY,
    SITEVERIFY_URL,
    TurnstileConfig,
    TurnstileVerifier,
    Verification,
)
from tests.conftest import FakeCvAnalyzer, FakeCvMatcher, FakeDetector, FakeGenerator

SECRET = "test-secret-not-real"
TOKEN = "token-from-the-widget"
CONFIG = TurnstileConfig(site_key="site-key", secret_key=SECRET, hostnames=frozenset({"interview.example"}))


def _siteverify(answer, status=200, requests=None):
    def handle(request: httpx.Request) -> httpx.Response:
        if requests is not None:
            requests.append(request)
        if isinstance(answer, Exception):
            raise answer
        body = answer if isinstance(answer, str) else json.dumps(answer)
        return httpx.Response(status, text=body)

    return httpx.MockTransport(handle)


def _ok(**overrides):
    return {"success": True, "action": "interview", "hostname": "interview.example", "error-codes": []} | overrides


# ---------- Siteverify ----------


def test_a_valid_token_passes_and_is_sent_with_secret_and_ip():
    requests = []
    verifier = TurnstileVerifier(CONFIG, remote_ip="203.0.113.7", transport=_siteverify(_ok(), requests=requests))
    assert verifier.verify(TOKEN) == Verification.PASSED
    [request] = requests
    assert str(request.url) == SITEVERIFY_URL and request.method == "POST"
    assert parse_qs(request.content.decode()) == {"secret": [SECRET], "response": [TOKEN], "remoteip": ["203.0.113.7"]}


def test_without_a_known_ip_no_remoteip_is_sent():
    requests = []
    TurnstileVerifier(CONFIG, transport=_siteverify(_ok(), requests=requests)).verify(TOKEN)
    assert "remoteip" not in parse_qs(requests[0].content.decode())


@pytest.mark.parametrize(
    "answer",
    [
        {"success": False, "error-codes": ["invalid-input-response"]},
        {"success": False, "error-codes": ["timeout-or-duplicate"]},  # a token is redeemed once only
        {"success": "true", "action": "interview", "hostname": "interview.example"},  # not the boolean
        _ok(action="login"),  # a token issued for another form
        _ok(hostname="evil.example"),  # issued on another site with our site key
        _ok(hostname=None),
    ],
)
def test_tokens_that_are_not_for_this_app_are_rejected(answer):
    assert TurnstileVerifier(CONFIG, transport=_siteverify(answer)).verify(TOKEN) == Verification.REJECTED


def test_hostnames_are_compared_case_insensitively():
    assert TurnstileVerifier(CONFIG, transport=_siteverify(_ok(hostname="Interview.Example"))).verify(TOKEN) == (
        Verification.PASSED
    )


@pytest.mark.parametrize("token", ["", "x" * 2049, None])
def test_empty_or_oversized_tokens_are_rejected_without_a_request(token):
    requests = []
    verifier = TurnstileVerifier(CONFIG, transport=_siteverify(_ok(), requests=requests))
    assert verifier.verify(token) == Verification.REJECTED and requests == []


@pytest.mark.parametrize(
    ("answer", "status"),
    [
        (httpx.ConnectError("down"), 200),
        (httpx.ReadTimeout("slow"), 200),
        ({"success": True}, 500),
        ("<html>not json</html>", 200),
        ([1, 2, 3], 200),
        ({"success": False, "error-codes": ["internal-error"]}, 200),
    ],
)
def test_siteverify_failures_fail_closed_as_unavailable(answer, status):
    assert TurnstileVerifier(CONFIG, transport=_siteverify(answer, status)).verify(TOKEN) == Verification.UNAVAILABLE


def test_neither_token_nor_secret_is_logged(caplog):
    caplog.set_level(logging.DEBUG)
    for answer in ({"success": False, "error-codes": ["invalid-input-secret"]}, httpx.ConnectError(TOKEN)):
        TurnstileVerifier(CONFIG, transport=_siteverify(answer)).verify(TOKEN)
    assert caplog.records and TOKEN not in caplog.text and SECRET not in caplog.text


def test_the_check_is_configured_from_the_environment(monkeypatch):
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", "")
    assert TurnstileConfig.from_env() is None  # off without a secret
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", SECRET)
    monkeypatch.delenv("TURNSTILE_SITE_KEY", raising=False)
    monkeypatch.delenv("TURNSTILE_HOSTNAMES", raising=False)
    config = TurnstileConfig.from_env()
    assert config.site_key == DEFAULT_SITE_KEY and config.hostnames == frozenset(DEFAULT_HOSTNAMES)
    monkeypatch.setenv("TURNSTILE_SITE_KEY", "other-site-key")
    monkeypatch.setenv("TURNSTILE_HOSTNAMES", " Interview.Example , localhost ,")
    config = TurnstileConfig.from_env()
    assert config.site_key == "other-site-key" and config.hostnames == {"interview.example", "localhost"}


# ---------- enforcement in the controller ----------


class FakeHumanCheck:
    """Stands in for `TurnstileVerifier`: answers with the given results in turn and records the tokens."""

    site_key, action = "site-key", "interview"

    def __init__(self, *results: Verification):
        self.results = list(results) or [Verification.PASSED]
        self.tokens: list[str] = []

    def verify(self, token: str) -> Verification:
        self.tokens.append(token)
        return self.results.pop(0) if len(self.results) > 1 else self.results[0]


@pytest.fixture
def services():
    return {
        "generator": FakeGenerator(),
        "detector": FakeDetector(),
        "cv_analyzer": FakeCvAnalyzer(),
        "cv_matcher": FakeCvMatcher(),
    }


def _controller(services, *results, human_check=True):
    check = FakeHumanCheck(*results) if human_check else None
    return InterviewController({}, human_check=check, **services), check


def test_no_ai_step_runs_before_the_check(services):
    controller, _ = _controller(services)
    assert controller.needs_human_check
    controller.submit_job_url("https://boards.greenhouse.io/acme/jobs/123")
    controller.detect_position()
    controller.use_demo_cv()
    controller.analyze_cv()
    assert not controller.start("Backend Developer") and controller.state.stage == Stage.LOADING
    controller.load_questions()
    state = controller.state
    assert (
        services["detector"].calls == [] and services["cv_analyzer"].calls == [] and services["generator"].calls == []
    )
    assert state.url_error.key == state.cv_error.key == state.error.key == "usage.human_check"
    assert state.stage == Stage.START and not controller.limit_reached  # not the daily-limit panel


def test_passing_the_check_resumes_the_refused_steps(services):
    controller, check = _controller(services)
    controller.submit_job_url("https://boards.greenhouse.io/acme/jobs/123")
    controller.detect_position()
    controller.use_demo_cv()
    controller.analyze_cv()
    controller.verify_human(TOKEN)
    state = controller.state
    assert check.tokens == [TOKEN] and state.human_verified and not controller.needs_human_check
    assert state.detection_pending and state.cv_pending and state.url_error is None and state.cv_error is None
    assert state.usage_notice is None
    controller.detect_position()
    controller.analyze_cv()
    assert state.detected_position and state.candidate_profile
    controller.verify_human("another")  # already verified: no second request
    assert check.tokens == [TOKEN]


def test_the_cv_match_waits_for_the_check_instead_of_failing(services):
    controller, _ = _controller(services)
    controller.use_demo_cv()
    controller.verify_human(TOKEN)
    controller.analyze_cv()
    controller.state.human_verified = False  # e.g. a fresh session with a profile: no match before the check
    assert not controller.needs_cv_match("Backend Developer")
    controller.state.human_verified = True
    assert controller.needs_cv_match("Backend Developer")


@pytest.mark.parametrize(
    ("result", "key"),
    [(Verification.REJECTED, "human_check.rejected"), (Verification.UNAVAILABLE, "human_check.unavailable")],
)
def test_a_failed_check_asks_for_a_new_token(services, result, key):
    controller, check = _controller(services, result, Verification.PASSED)
    controller.verify_human(TOKEN)
    state = controller.state
    assert not state.human_verified and state.human_check_error.key == key and state.human_check_attempt == 1
    controller.verify_human("second-token")
    assert state.human_verified and state.human_check_error is None and check.tokens == [TOKEN, "second-token"]


def test_failed_tokens_are_limited_per_session(services):
    controller, check = _controller(services, Verification.REJECTED)
    for number in range(InterviewController.MAX_HUMAN_CHECK_ATTEMPTS + 2):
        controller.verify_human(f"token-{number}")
    assert len(check.tokens) == InterviewController.MAX_HUMAN_CHECK_ATTEMPTS  # no more requests to Siteverify
    assert controller.human_check_exhausted and controller.state.human_check_error.key == "human_check.reload"
    assert controller.needs_human_check  # still no AI


def test_a_widget_error_is_reported(services):
    controller, _ = _controller(services)
    controller.human_check_failed()
    assert controller.state.human_check_error.key == "human_check.widget_error"


def test_restart_keeps_the_check_and_clearing_the_data_forgets_it(services):
    controller, _ = _controller(services)
    controller.verify_human(TOKEN)
    controller.restart()
    assert controller.state.human_verified
    controller.clear_session()
    assert controller.needs_human_check


def test_without_the_check_nothing_changes(services):
    controller, _ = _controller(services, human_check=False)
    assert not controller.needs_human_check
    controller.verify_human(TOKEN)
    controller.human_check_failed()
    assert controller.state.human_check_error is None
    assert not controller.start("Backend Developer") and controller.state.stage == Stage.LOADING
    controller.load_questions()
    assert controller.state.stage == Stage.QUESTION


# ---------- start page ----------


def _start_page(monkeypatch, secret: str) -> AppTest:
    monkeypatch.setenv("TURNSTILE_SECRET_KEY", secret)
    at = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "app.py"), default_timeout=30)
    at.run()
    assert not at.exception
    return at


def test_the_start_page_shows_the_check_and_holds_start(monkeypatch):
    at = _start_page(monkeypatch, SECRET)
    assert at.button(key="start_btn").disabled
    assert any("Cloudflare Turnstile" in caption.value for caption in at.caption)
    assert at.session_state.app_state.human_verified is False


def test_without_a_secret_the_start_page_has_no_check(monkeypatch):
    at = _start_page(monkeypatch, "")
    assert not at.button(key="start_btn").disabled
    assert not any("Cloudflare Turnstile" in caption.value for caption in at.caption)
