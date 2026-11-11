"""Streamlit's fast reruns: a newer run of a session starts while the old one is still in its LLM call. The newer run
must not send the same request again; it waits for the old run's result (no BusyError, no second call)."""

import threading
import time

from interview.controllers import InterviewController, Stage
from interview.models import AnswerLength
from interview.services.usage_guard import UsageGuard, UsageLimits
from interview.services.usage_store import MemoryUsageStore
from tests.conftest import FakeCvAnalyzer, FakeCvMatcher, FakeDetector, FakeGenerator, FakeSummarizer, make_pdf


class Slow:
    """Wraps a fake service: its first call blocks until `release` is set (the old run, waiting for OpenRouter)."""

    def __init__(self, inner, method: str):
        self.inner, self.method = inner, method
        self.started, self.release = threading.Event(), threading.Event()
        setattr(self, method, self._call)

    def _call(self, *args, **kwargs):
        self.started.set()
        assert self.release.wait(5)
        return getattr(self.inner, self.method)(*args, **kwargs)

    @property
    def calls(self):
        return self.inner.calls


def runs(session: dict, usage: UsageGuard, **services):
    """A new controller per run, on the same session store, like `app.py` builds one on every run."""
    return lambda: InterviewController(session, usage=usage, **services)


def in_background(fn) -> threading.Thread:
    thread = threading.Thread(target=fn, daemon=True)
    thread.start()
    return thread


def release_soon(slow: Slow) -> None:
    threading.Timer(0.2, slow.release.set).start()


def test_fetch_clicked_while_the_link_field_change_is_detecting_makes_one_call():
    usage = UsageGuard(MemoryUsageStore(), "203.0.113.7", UsageLimits(hash_salt="pepper"))
    detector = Slow(FakeDetector(), "detect")
    run = runs({}, usage, detector=detector)

    run().submit_job_url("https://example.com/job")  # run 1: the field lost focus
    first = in_background(run().detect_position)
    assert detector.started.wait(5)

    second = run()  # run 2: the Fetch click, while run 1 waits for OpenRouter
    second.fetch_job_url("https://example.com/job")
    assert second.state.detection_pending
    release_soon(detector)
    second.detect_position()  # waits for run 1 instead of sending the request again
    first.join(5)

    assert len(detector.calls) == 1
    assert second.state.url_error is None
    assert second.state.detected_position.source_url == "https://example.com/job"
    assert not second.state.detection_pending


def test_another_tab_is_still_refused_while_a_step_runs():
    usage = UsageGuard(MemoryUsageStore(), "203.0.113.7", UsageLimits(hash_salt="pepper"))
    detector = Slow(FakeDetector(), "detect")
    run = runs({}, usage, detector=detector)
    run().submit_job_url("https://example.com/job")
    first = in_background(run().detect_position)
    assert detector.started.wait(5)

    other_tab = InterviewController({}, usage=usage, detector=FakeDetector())
    other_tab.submit_job_url("https://example.com/other")
    other_tab.detect_position()
    detector.release.set()
    first.join(5)
    assert other_tab.state.url_error.key == "usage.busy"


def test_a_changed_link_is_not_overwritten_by_the_old_detection():
    detector = Slow(FakeDetector(), "detect")
    session = {}
    run = runs(session, None, detector=detector)
    run().submit_job_url("https://example.com/old")
    first = in_background(run().detect_position)
    assert detector.started.wait(5)

    second = run()
    second.submit_job_url("https://example.com/new")  # a different link: its own detection
    detector.release.set()
    first.join(5)
    assert second.state.detected_position is None and second.state.detection_pending
    second.detect_position()
    assert second.state.detected_position.source_url == "https://example.com/new"


def test_a_rerun_during_question_generation_makes_one_call():
    generator = Slow(FakeGenerator(), "generate")
    run = runs({}, None, generator=generator)
    setup = run()
    setup.update_settings(0, 2, 0, 1, AnswerLength.STANDARD)
    setup.start("Backend Developer")
    assert setup.state.stage == Stage.LOADING
    first = in_background(run().load_questions)
    assert generator.started.wait(5)

    release_soon(generator)
    second = run()
    second.load_questions()  # e.g. the browser reconnected behind the loading overlay
    first.join(5)
    assert len(generator.calls) == 1
    assert second.state.stage == Stage.QUESTION and second.state.interviewer.count == 3


def test_a_rerun_during_cv_matching_waits_for_the_match():
    matcher = Slow(FakeCvMatcher(), "match")
    session = {}
    run = runs(session, None, cv_matcher=matcher)
    setup = InterviewController(session, cv_analyzer=FakeCvAnalyzer())
    setup.submit_cv("cv.pdf", make_pdf("Python developer"))
    setup.analyze_cv()
    first = in_background(lambda: run().match_cv("Backend Developer"))
    assert matcher.started.wait(5)

    second = run()
    assert second.needs_cv_match("Backend Developer")  # the match isn't there yet: the view calls match_cv
    release_soon(matcher)
    second.match_cv("Backend Developer")
    first.join(5)
    assert len(matcher.calls) == 1
    assert second.current_cv_match("Backend Developer") is not None
    assert not second.needs_cv_match("Backend Developer")


def test_a_rerun_during_the_summary_waits_for_it():
    summarizer = Slow(FakeSummarizer(), "summarize")
    session = {}
    run = runs(session, None, summarizer=summarizer)
    controller = run()
    controller.state.summary_pending = True
    controller.state.stage = Stage.RESULTS
    first = in_background(run().summarize)
    assert summarizer.started.wait(5)

    started = time.monotonic()
    release_soon(summarizer)
    second = run()
    assert second.state.summary_pending  # still pending: this rerun's view joins the summary
    second.summarize()
    first.join(5)
    assert time.monotonic() - started >= 0.15
    assert len(summarizer.calls) == 1 and not second.state.summary_pending
