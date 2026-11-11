import threading
from collections.abc import Iterator, MutableMapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional, Union

from interview.errors import (
    BusyError,
    CvAnalysisError,
    CvMatchError,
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


class InterviewController:
    """Application flow: owns the state, exposes one method per user action.

    Knows nothing about widgets — views pass raw input values in. `store` is
    `st.session_state` in the app and can be a plain dict in tests.
    """

    STATE_KEY = "app_state"
    STEP_LOCK_KEY = "ai_step_lock"  # held while this session runs an AI step (see `_ai_operation`)
    STEP_WAIT = 600  # seconds a run waits for its session's earlier AI step (= UsageGuard.LOCK_TTL)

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
        if self.STEP_LOCK_KEY not in store:
            store[self.STEP_LOCK_KEY] = threading.Lock()
        # Kept as plain references: once Streamlit has started a newer run of this session (fast reruns), every
        # `st.session_state` access in this run raises `StopException`. An AI step that finishes after that must
        # still store its result and release the lock — through these, without touching the store.
        self._state: AppState = store[self.STATE_KEY]
        self._lock: threading.Lock = store[self.STEP_LOCK_KEY]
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
        """Slow: validates the link, downloads the page and asks the LLM for the job title and details."""
        self.state.detection_pending = False
        try:
            with self._ai_operation():
                self.state.detected_position = self.detector.detect(self.state.job_url, self.state.language)
        except UsageLimitError as exc:
            self.state.url_error = self._refused(exc)
        except PositionDetectionError as exc:
            self.state.url_error = exc.message

    def clear_job_url(self) -> None:
        """Drop the link and the detected title so the user can type the title themselves."""
        self.state.job_url = ""
        self.state.detected_position = None
        self.state.url_error = None
        self.state.detection_pending = False

    # ---------- CV ----------

    def submit_cv(self, name: str, data: Optional[bytes]) -> None:
        """A CV file was uploaded (or removed: `data` None). Analysis runs in `analyze_cv()` so the view can show progress."""
        if not data:
            self.clear_cv()
            return
        self.state.cv_name = name or ""
        self.state.cv_data = data
        self.state.candidate_profile = None
        self.state.cv_error = None
        self.state.cv_pending = True
        self._reset_cv_match()

    def analyze_cv(self) -> None:
        """Slow: reads the PDF and asks the LLM for the candidate profile, in the app language."""
        self.state.cv_pending = False
        try:
            with self._ai_operation():
                self.state.candidate_profile = self.cv_analyzer.analyze(self.state.cv_data, self.state.language)
        except UsageLimitError as exc:
            self.state.cv_error = self._refused(exc)
        except CvAnalysisError as exc:
            self.state.cv_error = exc.message

    def clear_cv(self) -> None:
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
        return bool(self.state.candidate_profile and target and self.state.cv_match_for != self._match_key(target))

    def match_cv(self, position_name: str, description: str = "") -> None:
        """Slow: one LLM call. A failure is remembered for the same position too, so it isn't retried on every rerun."""
        target = self.match_target(position_name, description)
        if not (self.state.candidate_profile and target):
            return
        self._reset_cv_match()
        self.state.cv_match_for = self._match_key(target)
        try:
            with self._ai_operation():
                self.state.cv_match = self.cv_matcher.match(self.state.candidate_profile, target, self.state.language)
        except UsageLimitError as exc:
            self.state.cv_match_error = self._refused(exc)
        except CvMatchError as exc:
            self.state.cv_match_error = exc.message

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
            self.submit_cv(self.state.cv_name, self.state.cv_data)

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

    @property
    def _step_lock(self) -> threading.Lock:
        return self._lock

    @property
    def ai_step_running(self) -> bool:
        """An earlier run of this session is still in an AI step. Streamlit's fast reruns start a new run as soon as
        the user interacts (or the browser reconnects) instead of waiting for the old one, which carries on with its
        request and stores the result."""
        return self._step_lock.locked()

    def wait_for_ai_step(self) -> None:
        """Block until the earlier run's AI step has finished (the view shows an overlay, then reruns)."""
        if self._step_lock.acquire(timeout=self.STEP_WAIT):
            self._step_lock.release()

    @contextmanager
    def _ai_operation(self) -> Iterator[None]:
        """Around every slow AI step: one at a time per visitor (`BusyError` otherwise). Runs of the same session wait
        for each other instead (see `ai_step_running`): only another tab/session is refused. The limit itself is
        checked before every request, so a step with several requests runs until the limit is reached."""
        if not self._step_lock.acquire(timeout=self.STEP_WAIT):
            raise BusyError("usage.busy")
        try:
            if self.usage is None:
                yield
                return
            with self.usage.operation():
                yield
            self.state.usage_notice, self.state.offer_access_code = None, False  # it worked: an old notice is stale
        finally:
            self._step_lock.release()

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
            with self._ai_operation():
                if self.state.stage != Stage.LOADING:  # an earlier run of this session already did it
                    return
                questions = self.generator.generate(
                    self.state.position,
                    self.state.language,
                    profile=self.state.candidate_profile,
                    settings=self.state.settings,
                )
        except UsageLimitError as exc:
            self.state.error = self._refused(exc)
            self.state.stage = Stage.START
            return
        except Exception as exc:  # noqa: BLE001 — any API problem is reported on the start page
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
        questions = state.interviewer.questions
        previous = state.result.evaluations if state.result else [None] * len(questions)
        todo = [i for i, ev in enumerate(previous) if ev is None or not ev.is_evaluated]
        try:
            with self._ai_operation():
                if state.stage != Stage.EVALUATING:  # an earlier run of this session already did it
                    return
                fresh = self.evaluator.evaluate_all(
                    [questions[i] for i in todo],
                    state.position,
                    state.language,
                    profile=state.candidate_profile,
                    answer_length=state.settings.answer_length,
                ).evaluations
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
        state.summary_pending = False
        try:
            with self._ai_operation():
                state.summary = self.summarizer.summarize(
                    state.result,
                    state.position,
                    state.language,
                    profile=state.candidate_profile,
                    answer_length=state.settings.answer_length,
                )
        except UsageLimitError as exc:
            state.summary_error = self._refused(exc)
        except SummaryError as exc:
            state.summary_error = exc.message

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

    # ---------- restart ----------

    def restart(self) -> None:
        # The language, the interview settings and the model are the user's choices: kept for the next interview.
        state = self.state
        self._state = AppState(language=state.language, settings=state.settings, model=state.model)
        self._store[self.STATE_KEY] = self._state
