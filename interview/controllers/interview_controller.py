from dataclasses import dataclass, field
from enum import Enum
from typing import Any, MutableMapping, Optional

from interview.models.interviewer import Interviewer
from interview.models.position import Position
from interview.models.evaluation import InterviewResult
from interview.services.evaluator import AnswerEvaluator
from interview.services.question_generator import QuestionGenerator


class Stage(str, Enum):
    START = "start"
    LOADING = "loading"
    QUESTION = "question"
    RESULTS = "results"


@dataclass
class AppState:
    """Everything the app remembers between Streamlit reruns."""

    stage: Stage = Stage.START
    position: Position = field(default_factory=Position)
    interviewer: Optional[Interviewer] = None
    result: Optional[InterviewResult] = None
    error: Optional[str] = None  # shown on the start page (e.g. API failure)
    notice: Optional[str] = None  # one-off message for the question page (e.g. empty answer)


class InterviewController:
    """Application flow: owns the state, exposes one method per user action.

    Knows nothing about widgets — views pass raw input values in. `store` is
    `st.session_state` in the app and can be a plain dict in tests.
    """

    STATE_KEY = "app_state"

    def __init__(
        self,
        store: MutableMapping[str, Any],
        generator: Optional[QuestionGenerator] = None,
        evaluator: Optional[AnswerEvaluator] = None,
    ):
        self._store = store
        self.generator = generator or QuestionGenerator()
        self.evaluator = evaluator or AnswerEvaluator()
        if self.STATE_KEY not in store:
            store[self.STATE_KEY] = AppState()

    # ---------- read access for views ----------

    @property
    def state(self) -> AppState:
        return self._store[self.STATE_KEY]

    @property
    def question_count(self) -> int:
        return self.generator.count

    def pop_notice(self) -> Optional[str]:
        notice, self.state.notice = self.state.notice, None
        return notice

    # ---------- start ----------

    def start(self, position_name: str) -> bool:
        """Begin an interview. Returns True if the user must confirm a general interview first."""
        self.state.position = Position(name=position_name)
        self.state.error = None
        if self.state.position.is_general:
            return True
        self.state.stage = Stage.LOADING
        return False

    def confirm_general_interview(self) -> None:
        self.state.stage = Stage.LOADING

    def load_questions(self) -> None:
        """Generate the questions (slow LLM call), then go to the first question or back to start."""
        try:
            questions = self.generator.generate(self.state.position)
        except Exception as exc:  # noqa: BLE001 — any API problem is reported on the start page
            self.state.error = str(exc)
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
        self.state.result = self.evaluator.evaluate_all(self.state.interviewer.questions, self.state.position)
        self.state.stage = Stage.RESULTS

    # ---------- restart ----------

    def restart(self) -> None:
        self._store[self.STATE_KEY] = AppState()
