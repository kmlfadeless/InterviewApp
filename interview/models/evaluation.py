from dataclasses import dataclass
from typing import List, Optional

from interview.models.question import QuestionAbstract


@dataclass
class Evaluation:
    """Score for one answered question."""

    MAX_SCORE = 10  # class constant (not a dataclass field)

    question: QuestionAbstract
    score: int  # 0 (very bad) .. 10 (excellent)
    comment: str


@dataclass
class InterviewResult:
    evaluations: List[Evaluation]

    @property
    def total(self) -> int:
        return sum(e.score for e in self.evaluations)

    @property
    def max_total(self) -> int:
        return Evaluation.MAX_SCORE * len(self.evaluations)

    @property
    def percent(self) -> Optional[int]:
        """Overall score on a 0–100 scale, or None when nothing was evaluated."""
        return round(100 * self.total / self.max_total) if self.max_total else None
