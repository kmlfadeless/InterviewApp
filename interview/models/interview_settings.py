from dataclasses import dataclass
from enum import Enum
from typing import Dict

from interview.models.question import QuestionCategory


class AnswerLength(str, Enum):
    """How much effort a proper answer takes — not the technical difficulty. From least to most:
    SUPER_EASY means no writing at all: every question is answered by choosing from options."""

    SUPER_EASY = "super_easy"
    SHORT = "short"
    STANDARD = "standard"
    DETAILED = "detailed"

    @property
    def is_choice(self) -> bool:
        """Questions are answered by choosing options (`QuestionChoice`) instead of writing text."""
        return self == AnswerLength.SUPER_EASY

    @property
    def prompt_hint(self) -> str:
        """What the LLM is told about the expected answers (questions are scoped and graded by it)."""
        return _PROMPT_HINTS[self]


_PROMPT_HINTS = {
    AnswerLength.SUPER_EASY: (
        "SUPER EASY: the candidate writes nothing. Every question is a multiple-choice question in the "
        "multiple-choice format: the candidate picks the right option, or all right options when several are "
        "correct. Keep the questions and the options short and unambiguous."
    ),
    AnswerLength.SHORT: (
        "SHORT answers: every question must be fully answerable in 1-3 sentences (about 15-60 words): one focused "
        "point, a definition, a single example, a choice with a one-line reason. Never ask for designs, comparisons "
        "of several options, step-by-step procedures or long stories."
    ),
    AnswerLength.STANDARD: (
        "STANDARD answers: every question should need one or two paragraphs (about 60-200 words): an explanation "
        "with an example, or a short account of one situation."
    ),
    AnswerLength.DETAILED: (
        "DETAILED answers: every question should need a thorough answer of several paragraphs (about 200-500 "
        "words): a design with trade-offs, a step-by-step approach, a comparison of options, or a complete story "
        "with context, own actions and results."
    ),
}


@dataclass
class InterviewSettings:
    """What the candidate chose on the start page: how many questions of each category and how long the answers are.

    Questions about the CV are only asked when a CV was analysed. Code-review questions are part of the hard-skill
    questions (`code_review_questions` of the `hard_questions` are code reviews), so there are never more of them.
    """

    MAX_PER_CATEGORY = 20

    cv_questions: int = 2
    hard_questions: int = 7
    soft_questions: int = 3
    code_review_questions: int = 0
    answer_length: AnswerLength = AnswerLength.STANDARD

    def __post_init__(self) -> None:
        self.cv_questions = self._clamp(self.cv_questions)
        self.hard_questions = self._clamp(self.hard_questions)
        self.soft_questions = self._clamp(self.soft_questions)
        self.code_review_questions = min(self._clamp(self.code_review_questions), self.hard_questions)
        self.answer_length = AnswerLength(self.answer_length)

    @classmethod
    def _clamp(cls, value: int) -> int:
        return min(max(int(value), 0), cls.MAX_PER_CATEGORY)

    def counts(self, has_cv: bool) -> Dict[QuestionCategory, int]:
        """Questions per category, in the order they are asked; categories with none are left out."""
        counts = {
            QuestionCategory.CV: self.cv_questions if has_cv else 0,
            QuestionCategory.HARD: self.hard_questions - self.code_review_questions,
            QuestionCategory.CODE_REVIEW: self.code_review_questions,
            QuestionCategory.SOFT: self.soft_questions,
        }
        return {category: count for category, count in counts.items() if count}

    def total(self, has_cv: bool) -> int:
        return sum(self.counts(has_cv).values())
