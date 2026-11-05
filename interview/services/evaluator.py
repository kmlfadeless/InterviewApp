from typing import List

from interview.models.evaluation import Evaluation, InterviewResult
from interview.models.position import Position
from interview.models.question import QuestionAbstract


class AnswerEvaluator:
    """Scores answers from 0 to Evaluation.MAX_SCORE. Currently a dummy that rates everything as Good."""

    DUMMY_SCORE = 8  # TODO: replace with a real LLM-based evaluation

    def evaluate(self, question: QuestionAbstract, position: Position) -> Evaluation:
        return Evaluation(question=question, score=self.DUMMY_SCORE, comment="Good")

    def evaluate_all(self, questions: List[QuestionAbstract], position: Position) -> InterviewResult:
        return InterviewResult([self.evaluate(q, position) for q in questions])
