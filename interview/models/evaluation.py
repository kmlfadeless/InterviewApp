from dataclasses import dataclass, field
from typing import List, Optional

from interview.models.question import QuestionAbstract


@dataclass(frozen=True)
class Mistake:
    """A factual/technical error in an answer: what the candidate said and what is actually correct."""

    wrong: str
    correct: str


@dataclass
class Evaluation:
    """Score for one answered question, with the reasons for it (all texts in the app language)."""

    MAX_SCORE = 10  # class constant (not a dataclass field)

    question: QuestionAbstract
    score: Optional[int]  # 0 (very bad) .. 10 (excellent); None: the answer could not be evaluated
    comment: str  # explanation of the score
    mistakes: List[Mistake] = field(default_factory=list)
    expected_answer: Optional[str] = None  # what a proper answer would contain, for weak/incomplete answers

    @property
    def is_evaluated(self) -> bool:
        return self.score is not None


@dataclass
class InterviewResult:
    evaluations: List[Evaluation]

    @property
    def evaluated(self) -> List[Evaluation]:
        return [e for e in self.evaluations if e.is_evaluated]

    @property
    def total(self) -> int:
        """Points the candidate received."""
        return sum(e.score for e in self.evaluated)

    @property
    def max_total(self) -> int:
        """Points that could be received: MAX_SCORE per evaluated question (so it grows with the question count)."""
        return Evaluation.MAX_SCORE * len(self.evaluated)

    @property
    def percent(self) -> Optional[int]:
        """Overall score on a 0–100 scale, or None when nothing was evaluated."""
        return round(100 * self.total / self.max_total) if self.max_total else None
