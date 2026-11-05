from dataclasses import dataclass
from typing import List

from interview.position import Position
from interview.question import QuestionAbstract


@dataclass
class Evaluation:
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
        return AnswerEvaluator.MAX_SCORE * len(self.evaluations)

    @property
    def percent(self) -> int:
        return round(100 * self.total / self.max_total) if self.max_total else 0


class AnswerEvaluator:
    """Scores answers from 0 to 10. Currently a dummy that rates everything as Good."""

    MAX_SCORE = 10
    DUMMY_SCORE = 8  # TODO: replace with a real LLM-based evaluation

    def evaluate(self, question: QuestionAbstract, position: Position) -> Evaluation:
        return Evaluation(question=question, score=self.DUMMY_SCORE, comment="Good")

    def evaluate_all(self, questions: List[QuestionAbstract], position: Position) -> InterviewResult:
        return InterviewResult([self.evaluate(q, position) for q in questions])
