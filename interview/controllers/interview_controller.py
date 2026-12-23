import logging
import secrets
import threading
from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional, Union

from interview.errors import (
    CvAnalysisError,
    CvMatchError,
    EvaluationRefusedError,
    PositionDetectionError,
    SummaryError,
    UsageLimitError,
)
from interview.i18n import Message, translate
from interview.models.candidate_profile import CandidateProfile
from interview.models.cv_match import CvMatch
from interview.models.evaluation import Evaluation, InterviewResult
from interview.models.interview_settings import AnswerLength, InterviewSettings
from interview.models.interview_summary import InterviewSummary
from interview.models.interviewer import Interviewer
from interview.models.language import Language
from interview.models.llm_model import LlmModel
from interview.models.position import Position
from interview.services.cv_analyzer import CvAnalyzer
from interview.services.cv_matcher import CvMatcher
from interview.services.evaluator import AnswerEvaluator
from interview.services.interview_summarizer import InterviewSummarizer
from interview.services.position_detector import PositionDetector
from interview.services.question_generator import QuestionGenerator
from interview.services.result_pdf import build_result_pdf
from interview.services.usage_guard import AccessCodeResult, UsageGuard

log = logging.getLogger(__name__)

# A fictional CV bundled with the app, so visitors can try the CV features without their own (no consent needed).
DEMO_CV_FILE = Path(__file__).resolve().parents[1] / "assets" / "demo_cv.pdf"
DEMO_CV_NAME = "demo_cv.pdf"


class Stage(str, Enum):
    START = "start"
    LOADING = "loading"
    QUESTION = "question"
    EVALUATING = "evaluating"
    RESULTS = "results"


@dataclass
class AppState:
    """Everything the app remembers between Streamlit reruns."""

    stage: Stage = Stage.START
    language: Language = field(default_factory=Language.default)  # app language: UI texts, LLM input and output
    position: Position = field(default_factory=Position)
    settings: InterviewSettings = field(default_factory=InterviewSettings)  # question counts and answer length
    model: LlmModel = field(default_factory=LlmModel.default)  # the LLM every call goes to
    interviewer: Optional[Interviewer] = None
    result: Optional[InterviewResult] = None
    # Overall feedback on the results page, written after the evaluation (`summary_pending` → `summarize()`)
    summary: Optional[InterviewSummary] = None
    summary_error: Optional[Message] = None
    summary_pending: bool = False
    # Spending limit: shown on the start and results pages after an AI step was refused because of it
    usage_notice: Optional[Message] = None
    offer_access_code: bool = False  # an access code could raise today's limit
    access_code_feedback: Optional[Message] = None  # answer to the last access code entered
    error: Optional[Message] = None  # shown on the start page (e.g. API failure)
    # Job-posting link on the start page
    job_url: str = ""
    detected_position: Optional[Position] = None  # detected from the link; set => title field is locked
    url_error: Optional[Message] = None
    detection_pending: bool = False  # a link was submitted; the view runs `detect_position()` next
    notice: Optional[Message] = None  # one-off message for the question page (e.g. empty answer)
    # Optional CV (PDF) on the start page
    # The candidate's consent to send their own CV to the AI providers (checkbox above the uploader). Without it the
    # uploader is disabled; withdrawing it drops the CV and its analysis. The bundled demo CV needs no consent.
    cv_consent: bool = False
    cv_demo: bool = False  # the CV is the bundled fictional demo CV
    cv_name: str = ""  # file name as uploaded
    cv_data: Optional[bytes] = None  # kept to analyse it again after a language switch
    candidate_profile: Optional[CandidateProfile] = None  # set => the CV was analysed successfully
    cv_error: Optional[Message] = None
    cv_pending: bool = False  # a CV was uploaded; the view runs `analyze_cv()` next
    # How well the CV matches the position (start page); computed for `cv_match_for`
    cv_match: Optional[CvMatch] = None
    cv_match_error: Optional[Message] = None
    cv_match_for: Optional[str] = None  # key of the position + language the match (or its error) is for

    @property
    def detected_title(self) -> Optional[str]:
        return self.detected_position.name if self.detected_position else None


class _StepJoined(Exception):
    """This run waited for the same AI step of an earlier run of its session, which stored the result."""


class RunningSteps:
    """The AI steps running in one browser session, shared by all its runs (kept in the session store).

    Streamlit's fast reruns start a new run as soon as the user interacts, while the old run carries on with its
    request (e.g. a link typed, then Fetch clicked: one rerun for the field, one for the button). A run that asks for a
    step that is already running doesn't send the request again: it waits for that run, which stores the result in the
    shared `AppState`, and then shows it. Different steps never wait for each other."""

    WAIT = 600  # seconds at most (= UsageGuard.LOCK_TTL); the step's own request times out long before

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: dict[str, threading.Event] = {}

    def is_running(self, step: str) -> bool:
        with self._lock:
            return step in self._events

    @contextmanager
    def once(self, step: str) -> Iterator[bool]:
        """Yields True for the run that does the step; False (after the step is done) for runs that joined it."""
        with self._lock:
            event = self._events.get(step)
            first = event is None
            if first:
                event = self._events[step] = threading.Event()
        if not first:
            event.wait(self.WAIT)
            yield False
            return
        try:
            yield True
        finally:
            with self._lock:
                self._events.pop(step, None)
            event.set()


class InterviewController:
    """Application flow: owns the state, exposes one method per user action.

    Knows nothing about widgets — views pass raw input values in. `store` is
    `st.session_state` in the app and can be a plain dict in tests.
    """

    STATE_KEY = "app_state"
    SESSION_KEY = "usage_session"  # random id of this browser session for the visitor's operation lock
    STEPS_KEY = "ai_steps"  # `RunningSteps` of this browser session

    def __init__(
        self,
        store: MutableMapping[str, Any],
        generator: Optional[QuestionGenerator] = None,
        evaluator: Optional[AnswerEvaluator] = None,
        detector: Optional[PositionDetector] = None,
        cv_analyzer: Optional[CvAnalyzer] = None,
        cv_matcher: Optional[CvMatcher] = None,
        summarizer: Optional[InterviewSummarizer] = None,
        usage: Optional[UsageGuard] = None,
    ):
        self._store = store
        self.generator = generator or QuestionGenerator()
        self.evaluator = evaluator or AnswerEvaluator()
        self.detector = detector or PositionDetector()
        self.cv_analyzer = cv_analyzer or CvAnalyzer()
        self.cv_matcher = cv_matcher or CvMatcher()
        self.summarizer = summarizer or InterviewSummarizer()
        self.usage = usage  # the visitor's spending limit (None: unlimited, e.g. in tests)
        if self.STATE_KEY not in store:
            store[self.STATE_KEY] = AppState()
        if self.SESSION_KEY not in store:
            store[self.SESSION_KEY] = secrets.token_hex(8)
        self._session: str = store[self.SESSION_KEY]
        if self.STEPS_KEY not in store:
            store[self.STEPS_KEY] = RunningSteps()
        # Plain references, not store lookups: once Streamlit has started a newer run of this session, every
        # `st.session_state` access in this run raises `StopException`, but a step that finishes after that must
        # still store its result (a newer run may be waiting for it, see `RunningSteps`).
        self._state: AppState = store[self.STATE_KEY]
        self._steps: RunningSteps = store[self.STEPS_KEY]
        self._configure_connectors()

    # ---------- read access for views ----------

    @property
    def state(self) -> AppState:
        return self._state

    @property
    def question_count(self) -> int:
        """Questions the interview will have with the current settings; those about the CV only if one was analysed."""
        return self.state.settings.total(has_cv=self.state.candidate_profile is not None)

    def t(self, key: Union[str, Message], **params: Any) -> str:
        """UI text in the current app language (a locale key or a `Message`)."""
        return translate(self.state.language, key, **params)

    @property
    def can_change_language(self) -> bool:
        """Only before the interview starts: questions are generated in the chosen language."""
        return self.state.stage == Stage.START

    def pop_notice(self) -> Optional[Message]:
        notice, self.state.notice = self.state.notice, None
        return notice

    # ---------- job link ----------

    def submit_job_url(self, url: str) -> None:
        """A link was entered/changed. Detection itself runs in `detect_position()` so the view can show progress."""
        self.state.job_url = (url or "").strip()
        self.state.detected_position = None
        self.state.url_error = None
        self.state.detection_pending = bool(self.state.job_url)

    def fetch_job_url(self, url: str) -> None:
        """The Fetch button was pressed: like `submit_job_url`, but also retries an unchanged link
        and tells the user when the field is empty instead of silently doing nothing."""
        self.submit_job_url(url)
        if not self.state.job_url:
            self.state.url_error = Message("error.url_empty")

    def detect_position(self) -> None:
        """Slow: validates the link (recognised job platform, one posting), imports the posting where the platform
        allows it and asks the LLM for the job title and details. On failure the typed title and description stay."""
        state, url, language = self.state, self.state.job_url, self.state.language
        current = lambda: state.job_url == url and state.language == language  # noqa: E731 — not changed meanwhile
        try:
            # Stays pending until done: a rerun meanwhile joins this detection instead of showing the page without it.
            with self._ai_operation(f"detect|{language.code}|{url}"):
                position = self.detector.detect(url, language, client=self._visitor())
                if current():
                    state.detected_position = position
        except _StepJoined:
            return
        except UsageLimitError as exc:
            if current():
                state.url_error = self._refused(exc)
        except PositionDetectionError as exc:
            if current():
                state.url_error = exc.message
        finally:
            if current():
                state.detection_pending = False

    def _visitor(self) -> str:
        """Who the import rate limit counts: the visitor (hashed IP) or, without a usage guard, this browser session."""
        return self.usage.visitor if self.usage is not None else self._session

    def clear_job_url(self) -> None:
        """Drop the link and the detected title so the user can type the title themselves."""
        self.state.job_url = ""
        self.state.detected_position = None
        self.state.url_error = None
        self.state.detection_pending = False

    # ---------- CV ----------

    def submit_cv(self, name: str, data: Optional[bytes], demo: bool = False) -> None:
        """A CV file was uploaded (or removed: `data` None). Analysis runs in `analyze_cv()` so the view can show progress.
        The view only offers the uploader after the candidate's consent (`set_cv_consent`); `demo` marks the bundled CV.
        A real CV without that consent is refused here too: nothing of it is kept."""
        if not data or not (demo or self.state.cv_consent):
            self.clear_cv()
            return
        self.state.cv_demo = demo
        self.state.cv_name = name or ""
        self.state.cv_data = data
        self.state.candidate_profile = None
        self.state.cv_error = None
        self.state.cv_pending = True
        self._reset_cv_match()

    def analyze_cv(self) -> None:
        """Slow: reads the PDF and asks the LLM for the candidate profile, in the app language. A real CV is only sent
        with the candidate's consent."""
        state, data, language = self.state, self.state.cv_data, self.state.language
        if not data or not (state.cv_demo or state.cv_consent):
            self.clear_cv()
            return
        current = lambda: state.cv_data is data and state.language == language  # noqa: E731 — not changed meanwhile
        try:
            # Stays pending until done: a rerun meanwhile joins this analysis instead of starting another one.
            with self._ai_operation(f"cv|{language.code}|{id(data)}"):
                profile = self.cv_analyzer.analyze(data, language)
                if current():
                    state.candidate_profile = profile
        except _StepJoined:
            return
        except UsageLimitError as exc:
            if current():
                state.cv_error = self._refused(exc)
        except CvAnalysisError as exc:
            if current():
                state.cv_error = exc.message
        finally:
            if current():
                state.cv_pending = False

    def use_demo_cv(self) -> None:
        """Analyse the bundled fictional CV instead of the candidate's own."""
        self.submit_cv(DEMO_CV_NAME, DEMO_CV_FILE.read_bytes(), demo=True)

    def set_cv_consent(self, consent: bool) -> None:
        """The consent checkbox above the uploader. Withdrawn: the candidate's own CV, its analysis (a running one is
        discarded, see `analyze_cv`) and its match are dropped from the session; the demo CV stays."""
        self.state.cv_consent = bool(consent)
        if not consent and (self.state.cv_data or self.state.candidate_profile) and not self.state.cv_demo:
            self.clear_cv()

    def clear_cv(self) -> None:
        self.state.cv_demo = False
        self.state.cv_name = ""
        self.state.cv_data = None
        self.state.candidate_profile = None
        self.state.cv_error = None
        self.state.cv_pending = False
        self._reset_cv_match()

    # ---------- CV match with the position ----------

    @staticmethod
    def typed_position(position_name: str, description: str = "") -> Position:
        """The position as typed by hand: a title and, optionally, a pasted job description (capped)."""
        text = (description or "").strip()[: Position.MAX_DESCRIPTION_LENGTH].strip()
        return Position(name=position_name or "", description=text or None)

    def match_target(self, position_name: str, description: str = "") -> Optional[Position]:
        """The position the CV is compared to: the one detected from the link (precise), else the typed title with
        its typed description (approximate without one), else None — with no title there is nothing to compare to."""
        if self.state.detected_position:
            return self.state.detected_position
        position = self.typed_position(position_name, description)
        return None if position.is_general else position

    def _match_key(self, position: Position) -> str:
        return f"{self.state.language.code}|{position.describe()}"

    def needs_cv_match(self, position_name: str, description: str = "") -> bool:
        """True when a CV is analysed and there is a position it hasn't been matched against yet."""
        target = self.match_target(position_name, description)
        if not (self.state.candidate_profile and target):
            return False
        key = self._match_key(target)
        # Also while an earlier run of this session is matching: `match_cv` then waits for its result.
        return self.state.cv_match_for != key or self._steps.is_running(f"match|{key}")

    def match_cv(self, position_name: str, description: str = "") -> None:
        """Slow: one LLM call. A failure is remembered for the same position too, so it isn't retried on every rerun."""
        target = self.match_target(position_name, description)
        if not (self.state.candidate_profile and target):
            return
        state, key = self.state, self._match_key(target)
        if self._steps.is_running(f"match|{key}"):
            with self._steps.once(f"match|{key}"):  # wait for the earlier run's result
                return
        self._reset_cv_match()
        state.cv_match_for = key
        current = lambda: state.cv_match_for == key  # noqa: E731 — no other match started meanwhile
        try:
            with self._ai_operation(f"match|{key}"):
                match = self.cv_matcher.match(state.candidate_profile, target, state.language)
                if current():
                    state.cv_match = match
        except _StepJoined:
            return
        except UsageLimitError as exc:
            if current():
                state.cv_match_error = self._refused(exc)
        except CvMatchError as exc:
            if current():
                state.cv_match_error = exc.message

    def current_cv_match(self, position_name: str, description: str = "") -> Optional[CvMatch]:
        """The match for the current CV and position, or None (no CV/position, or not computed for it yet)."""
        target = self.match_target(position_name, description)
        if target and self.state.cv_match_for == self._match_key(target):
            return self.state.cv_match
        return None

    def current_cv_match_error(self, position_name: str, description: str = "") -> Optional[Message]:
        target = self.match_target(position_name, description)
        if target and self.state.cv_match_for == self._match_key(target):
            return self.state.cv_match_error
        return None

    def _reset_cv_match(self) -> None:
        self.state.cv_match = None
        self.state.cv_match_error = None
        self.state.cv_match_for = None

    # ---------- language ----------

    def set_language(self, language: Language) -> None:
        """Switch the app language (start page only). A position already detected from a link holds its title and
        details translated into the old language, so it is detected again in the new one (the view
        then runs `detect_position()` behind the loading overlay, as for a newly entered link)."""
        language = Language(language)
        if not self.can_change_language or language == self.state.language:
            return
        self.state.language = language
        detected = self.state.detected_position
        if detected and detected.language != language:
            self.submit_job_url(self.state.job_url)
        profile = self.state.candidate_profile
        if profile and profile.language != language:  # same for a CV profile
            self.submit_cv(self.state.cv_name, self.state.cv_data, demo=self.state.cv_demo)

    # ---------- LLM model ----------

    def set_model(self, model: LlmModel) -> None:
        """Choose the LLM (start page only, like the language: one interview is generated and graded by one model)."""
        if self.state.stage == Stage.START:
            self.state.model = LlmModel(model)
            self._configure_connectors()

    def _configure_connectors(self) -> None:
        """Point every service's OpenRouter connector at the chosen model and the visitor's spending limit, so every
        request is counted, whatever step makes it (fakes without a connector are skipped)."""
        services = (self.generator, self.evaluator, self.detector, self.cv_analyzer, self.cv_matcher, self.summarizer)
        for service in services:
            connector = getattr(service, "connector", None)
            if connector is not None:
                connector.model = self.state.model.value
                connector.usage = self.usage

    # ---------- spending limit ----------

    @contextmanager
    def _ai_operation(self, step: str) -> Iterator[None]:
        """Around every slow AI step: one at a time per visitor (`BusyError` otherwise). The limit itself is checked
        before every request, so a step with several requests runs until the limit is reached."""
        with self._steps.once(step) as first:
            if not first:
                raise _StepJoined  # an earlier run of this session did this very step and stored the result
            if self.usage is None:
                yield
                return
            with self.usage.operation(self._session):  # runs of this session take over; other tabs are refused
                yield
            self.state.usage_notice, self.state.offer_access_code = None, False  # it worked: an old notice is stale

    # Refusals that the limit panel explains (busy/unavailable are told at the step itself).
    LIMIT_KEYS = ("usage.limit_reached", "usage.elevated_limit_reached", "usage.service_limit_reached")

    @property
    def limit_reached(self) -> bool:
        """An AI step was refused because a daily limit is reached: the views show the limit panel."""
        notice = self.state.usage_notice
        return bool(notice and notice.key in self.LIMIT_KEYS)

    def _refused(self, exc: UsageLimitError) -> Message:
        """Remember why an AI step was refused (the views show it with the access code form) and return the message
        for the step's own error field."""
        self.state.usage_notice = exc.message
        self.state.offer_access_code = exc.offer_access_code
        self.state.access_code_feedback = None
        return exc.message

    def _note_limit(self) -> None:
        """After a step whose failures are swallowed (evaluation): find out whether the limit was the reason."""
        if self.usage is None:
            return
        try:
            self.usage.check()
        except UsageLimitError as exc:
            self._refused(exc)

    def submit_access_code(self, code: str) -> None:
        """A valid code raises today's limit; the steps that were refused because of the limit are retried."""
        state = self.state
        if self.usage is None or not (code or "").strip():
            return
        try:
            result, left = self.usage.unlock(code)
        except UsageLimitError as exc:
            state.access_code_feedback = exc.message
            return
        if result != AccessCodeResult.ACCEPTED:
            key = {AccessCodeResult.WRONG: "usage.code_wrong", AccessCodeResult.LOCKED: "usage.code_locked"}.get(
                result, "usage.code_unavailable"
            )
            state.access_code_feedback = Message(key, {"left": left})
            return
        state.usage_notice, state.offer_access_code = None, False
        state.access_code_feedback = Message("usage.code_accepted", {"limit": f"{self.usage.limits.elevated:.2f}"})
        self._resume_refused_steps()

    def _resume_refused_steps(self) -> None:
        """Run again what the limit stopped (the views pick up the pending flags behind their loading overlays)."""
        state = self.state

        def refused(message: Optional[Message]) -> bool:
            return bool(message and message.key.startswith("usage."))

        if refused(state.url_error) and state.job_url:
            state.url_error, state.detection_pending = None, True
        if refused(state.cv_error) and state.cv_data:
            state.cv_error, state.cv_pending = None, True
        if refused(state.cv_match_error):
            self._reset_cv_match()  # matched again on the next start-page run
        if refused(state.error):
            state.error = None
        if refused(state.summary_error) and state.stage == Stage.RESULTS:
            state.summary_error, state.summary_pending = None, True

    # ---------- settings ----------

    def update_settings(
        self,
        cv_questions: int,
        hard_questions: int,
        code_review_questions: int,
        soft_questions: int,
        answer_length: AnswerLength,
    ) -> None:
        """The start-page sliders (start page only). Counts are clamped to 0..`InterviewSettings.MAX_PER_CATEGORY`, and
        code-review questions to the hard-skill questions they are part of (fewer hard skills lower them too)."""
        if self.state.stage == Stage.START:
            self.state.settings = InterviewSettings(
                cv_questions=cv_questions,
                hard_questions=hard_questions,
                code_review_questions=code_review_questions,
                soft_questions=soft_questions,
                answer_length=answer_length,
            )

    # ---------- start ----------

    def start(self, position_name: str, description: str = "") -> bool:
        """Begin an interview. Returns True if the user must confirm a general interview first.

        A position detected from a job link (title + posting details) takes precedence over
        `position_name` and `description`; a manually typed title may come with a typed job description.
        With no questions chosen in the settings it stays on the start page with an error.
        """
        if not self.question_count:
            self.state.error = Message("start.no_questions")
            return False
        if self.state.detected_position:
            self.state.position = self.state.detected_position
        else:
            self.state.position = self.typed_position(position_name, description)
        self.state.error = None
        if self.state.position.is_general:
            return True
        self.state.stage = Stage.LOADING
        return False

    def confirm_general_interview(self) -> None:
        self.state.stage = Stage.LOADING

    def load_questions(self) -> None:
        """Generate the questions (slow LLM call), then go to the first question or back to start.
        The questions about the CV (if any) come first, then hard-skill and soft-skill ones."""
        try:
            with self._ai_operation("questions"):
                if self.state.stage != Stage.LOADING:
                    return
                questions = self.generator.generate(
                    self.state.position,
                    self.state.language,
                    profile=self.state.candidate_profile,
                    settings=self.state.settings,
                )
        except _StepJoined:
            return
        except UsageLimitError as exc:
            self.state.error = self._refused(exc)
            self.state.stage = Stage.START
            return
        except Exception as exc:  # noqa: BLE001 — any API problem is reported on the start page
            # The detail stays internal (never shown: it may hold configuration); only its type is logged.
            log.warning("Question generation failed: %s", type(exc).__name__)
            self.state.error = Message("start.load_failed", {"detail": str(exc)})
            self.state.stage = Stage.START
            return
        self.state.interviewer = Interviewer(questions)
        self.state.result = None
        self.state.stage = Stage.QUESTION

    # ---------- questions ----------

    def go_back(self, raw_answer: Any) -> None:
        """Save the current answer without validation and move to the previous question."""
        interviewer = self.state.interviewer
        interviewer.current.set_answer(raw_answer)
        interviewer.back()

    def go_next(self, raw_answer: Any) -> None:
        """Validate and save the current answer, then move on (or finish after the last question)."""
        interviewer = self.state.interviewer
        question = interviewer.current
        error = question.validate(raw_answer)
        if error:
            self.state.notice = error
            return
        question.set_answer(raw_answer)
        if interviewer.is_last:
            self.finish()
        else:
            interviewer.next()

    def finish(self) -> None:
        """All questions answered. The evaluation itself runs in `evaluate_answers()` so the view can show progress."""
        self.state.result = None
        self.state.stage = Stage.EVALUATING

    def evaluate_answers(self) -> None:
        """Slow: one LLM call per answer (in parallel), then show the results. After "Evaluate again" only the
        answers that couldn't be evaluated before are sent again. Answers that can't be evaluated (API error, spending
        limit, another AI step running) are marked as such, so this never fails."""
        state = self.state
        if state.stage != Stage.EVALUATING:
            return
        questions = state.interviewer.questions
        previous = state.result.evaluations if state.result else [None] * len(questions)
        todo = [i for i, ev in enumerate(previous) if ev is None or not ev.is_evaluated]
        try:
            with self._ai_operation("evaluate"):
                fresh = self.evaluator.evaluate_all(
                    [questions[i] for i in todo],
                    state.position,
                    state.language,
                    profile=state.candidate_profile,
                    answer_length=state.settings.answer_length,
                ).evaluations
        except _StepJoined:
            return
        except EvaluationRefusedError as exc:  # the limit left some answers unevaluated: keep the others
            self._refused(exc)
            fresh = exc.result.evaluations
        except UsageLimitError as exc:
            self._refused(exc)
            fresh = [Evaluation(questions[i], None, translate(state.language, "evaluation.failed")) for i in todo]
        evaluations = list(previous)
        for i, evaluation in zip(todo, fresh):
            evaluations[i] = evaluation
        state.result = InterviewResult(evaluations)
        if len(state.result.evaluated) < len(evaluations):
            self._note_limit()
        state.summary = state.summary_error = None
        # The summary comes next, behind its own overlay on the results page; nothing to sum up without real answers.
        state.summary_pending = bool(InterviewSummarizer.summarizable(state.result)) and not state.usage_notice
        state.stage = Stage.RESULTS

    def retry_evaluation(self) -> None:
        """ "Evaluate again" on the results page: the answers that couldn't be evaluated (the view runs
        `evaluate_answers()` next)."""
        result = self.state.result
        if self.state.stage == Stage.RESULTS and result and len(result.evaluated) < len(result.evaluations):
            self.state.stage = Stage.EVALUATING

    def summarize(self) -> None:
        """Slow: one LLM call over all evaluations. A failure leaves the scores in place and is shown as a warning."""
        state = self.state
        try:
            # Stays pending until done: a rerun meanwhile joins this summary instead of writing another one.
            with self._ai_operation("summary"):
                if not state.summary_pending:
                    return
                state.summary = self.summarizer.summarize(
                    state.result,
                    state.position,
                    state.language,
                    profile=state.candidate_profile,
                    answer_length=state.settings.answer_length,
                )
        except _StepJoined:
            return
        except UsageLimitError as exc:
            state.summary_error = self._refused(exc)
        except SummaryError as exc:
            state.summary_error = exc.message
        finally:
            state.summary_pending = False

    def retry_summary(self) -> None:
        """The summary failed and the candidate asked for another try (the view runs `summarize()` next)."""
        if self.state.stage == Stage.RESULTS and self.state.result:
            self.state.summary_error = None
            self.state.summary_pending = True

    def position_title(self) -> str:
        position = self.state.position
        return self.t("position.general") if position.is_general else position.title

    def result_pdf(self) -> Optional[bytes]:
        """The results (scores, evaluations and the summary if written) as a PDF in the app language; None before
        the results exist."""
        state = self.state
        if state.stage != Stage.RESULTS or not state.result:
            return None
        return build_result_pdf(state.result, state.summary, self.position_title(), self.t)

    # ---------- restart / clear ----------

    def clear_session(self) -> None:
        """The "Clear my data" button: forget everything this session holds (CV, profile, job details, questions, answers,
        evaluations, summary, consent). Only the language stays, so the page can still be read."""
        self._state = AppState(language=self.state.language)
        self._store[self.STATE_KEY] = self._state

    def restart(self) -> None:
        # The language, the interview settings and the model are the user's choices: kept for the next interview.
        state = self.state
        self._state = AppState(language=state.language, settings=state.settings, model=state.model)
        self._store[self.STATE_KEY] = self._state
