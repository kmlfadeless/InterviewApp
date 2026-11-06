from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any, Optional

from interview.i18n import Message


class QuestionCategory(str, Enum):
    """What a question checks; the order here is the order they are asked in."""

    CV = "cv"  # the experience the candidate's own CV claims
    HARD = "hard"  # hard skills: professional/technical knowledge the job requires
    CODE_REVIEW = "code_review"  # hard skills too: find what is wrong in a piece of code and how to change it
    SOFT = "soft"  # soft skills: communication, teamwork, responsibility, handling situations


@dataclass(frozen=True)
class CodeSnippet:
    """Code shown with a question (code review). Written by the LLM: always rendered as plain code."""

    code: str
    language: str = ""  # syntax highlighting hint, e.g. "python", "sql"; may be empty


class QuestionAbstract(ABC):
    """A single interview question and the candidate's answer to it.

    Subclasses define what kind of answer is expected (free text, options, ...). Any question may come with a
    `snippet` of code to look at; `reference` holds what a good answer should find (e.g. the problems planted in
    the code) — never shown to the candidate, only given to the evaluator.
    """

    def __init__(
        self,
        text: str,
        category: QuestionCategory = QuestionCategory.HARD,
        snippet: Optional[CodeSnippet] = None,
        reference: Sequence[str] = (),
    ):
        self.text = text.strip()
        self.answer: Any = None
        self.category = QuestionCategory(category)
        self.snippet = snippet
        self.reference: list[str] = list(reference)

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

    def __init__(
        self,
        text: str,
        answer: str = "",
        category: QuestionCategory = QuestionCategory.HARD,
        snippet: Optional[CodeSnippet] = None,
        reference: Sequence[str] = (),
    ):
        super().__init__(text, category=category, snippet=snippet, reference=reference)
        self.answer = answer

    def validate(self, answer: Any) -> Optional[Message]:
        if not isinstance(answer, str) or not answer.strip():
            return Message("question.empty_answer")
        return None

    def normalize(self, answer: Any) -> str:
        return (answer or "").strip()

    def answer_as_text(self) -> str:
        return self.answer or ""


class QuestionChoice(QuestionAbstract):
    """A question answered by choosing from `options` (no free text). The answer is a sorted list of option indices.

    With `multiple` the candidate may select several options ("select all that apply"), and one or more of them are
    correct; otherwise exactly one option is chosen and exactly one is correct. The correct options are known up
    front, so the answer is scored without the LLM (`score`); `explanation` says why they are correct.
    """

    answer_type = "choice"
    MIN_OPTIONS = 2
    MAX_OPTIONS = 6

    def __init__(
        self,
        text: str,
        options: Sequence[str],
        correct: Sequence[int],
        multiple: bool = False,
        explanation: Optional[str] = None,
        category: QuestionCategory = QuestionCategory.HARD,
        snippet: Optional[CodeSnippet] = None,
    ):
        super().__init__(text, category=category, snippet=snippet)
        self.options = [str(option).strip() for option in options]
        self.correct = sorted(set(correct))
        self.multiple = bool(multiple)
        self.explanation = explanation
        if not self.MIN_OPTIONS <= len(self.options) <= self.MAX_OPTIONS or not all(self.options):
            raise ValueError(f"A choice question needs {self.MIN_OPTIONS}-{self.MAX_OPTIONS} non-empty options.")
        if not self.correct or any(not 0 <= i < len(self.options) for i in self.correct):
            raise ValueError("The correct options must be valid option indices.")
        if not self.multiple and len(self.correct) != 1:
            raise ValueError("A single-choice question has exactly one correct option.")
        self.answer: list[int] = []

    def validate(self, answer: Any) -> Optional[Message]:
        chosen = self.normalize(answer)
        if not chosen or (not self.multiple and len(chosen) != 1):
            return Message("question.no_option")
        return None

    def normalize(self, answer: Any) -> list[int]:
        """Valid option indices, sorted and without duplicates; anything else is dropped."""
        if answer is None:
            return []
        values = answer if isinstance(answer, (list, tuple, set)) else [answer]
        return sorted(
            {v for v in values if isinstance(v, int) and not isinstance(v, bool) and 0 <= v < len(self.options)}
        )

    def answer_as_text(self) -> str:
        return "\n".join(self.options[i] for i in self.answer or [])

    @property
    def correct_options(self) -> list[str]:
        return [self.options[i] for i in self.correct]

    def score(self, max_score: int) -> int:
        """Single choice: all or nothing. Multiple choice: each correct option found counts, each wrong one selected
        takes one back (never below 0), so selecting everything doesn't pay off."""
        chosen = set(self.normalize(self.answer))
        if not self.multiple:
            return max_score if chosen == set(self.correct) else 0
        hits = len(chosen & set(self.correct))
        misses = len(chosen - set(self.correct))
        return round(max_score * max(0, hits - misses) / len(self.correct))
