from abc import ABC, abstractmethod
from enum import Enum
from typing import Any, Optional

from interview.i18n import Message


class QuestionCategory(str, Enum):
    """What a question checks; the order here is the order they are asked in."""

    CV = "cv"  # the experience the candidate's own CV claims
    HARD = "hard"  # hard skills: professional/technical knowledge the job requires
    SOFT = "soft"  # soft skills: communication, teamwork, responsibility, handling situations


class QuestionAbstract(ABC):
    """A single interview question and the candidate's answer to it.

    Subclasses define what kind of answer is expected (free text, options, ...).
    """

    def __init__(self, text: str, category: QuestionCategory = QuestionCategory.HARD):
        self.text = text.strip()
        self.answer: Any = None
        self.category = QuestionCategory(category)

    @property
    def about_cv(self) -> bool:
        """Asked about the candidate's own CV: the facts can't be checked, only plausibility and correctness."""
        return self.category == QuestionCategory.CV

    @property
    @abstractmethod
    def answer_type(self) -> str:
        """Short identifier of the expected answer format, e.g. "text"."""

    @abstractmethod
    def validate(self, answer: Any) -> Optional[Message]:
        """Return a (translatable) error message if `answer` is not acceptable, otherwise None."""

    @abstractmethod
    def normalize(self, answer: Any) -> Any:
        """Clean up a raw answer before it is stored."""

    @abstractmethod
    def answer_as_text(self) -> str:
        """Human/LLM-readable form of the stored answer."""

    def set_answer(self, answer: Any) -> None:
        self.answer = self.normalize(answer)

    @property
    def is_answered(self) -> bool:
        return self.validate(self.answer) is None

    def __repr__(self) -> str:
        return f"{type(self).__name__}({self.text!r})"


class QuestionText(QuestionAbstract):
    """A question answered in free text, with no predefined options."""

    answer_type = "text"

    def __init__(self, text: str, answer: str = "", category: QuestionCategory = QuestionCategory.HARD):
        super().__init__(text, category=category)
        self.answer = answer

    def validate(self, answer: Any) -> Optional[Message]:
        if not isinstance(answer, str) or not answer.strip():
            return Message("question.empty_answer")
        return None

    def normalize(self, answer: Any) -> str:
        return (answer or "").strip()

    def answer_as_text(self) -> str:
        return self.answer or ""
