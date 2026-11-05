from typing import List

from interview.i18n import translate
from interview.models.evaluation import Evaluation, InterviewResult
from interview.models.language import Language
from interview.models.position import Position
from interview.models.question import QuestionAbstract


class AnswerEvaluator:
    """Scores answers from 0 to Evaluation.MAX_SCORE. Currently a dummy that rates everything as Good."""

    DUMMY_SCORE = 8  # TODO: replace with a real LLM-based evaluation

    def evaluate(self, question: QuestionAbstract, position: Position,
                 language: Language = Language.default()) -> Evaluation:
        """`language`: the comment is shown to the candidate, so it is written in the app language."""
        return Evaluation(question=question, score=self.DUMMY_SCORE, comment=translate(language, "evaluation.dummy_comment"))

    def evaluate_all(self, questions: List[QuestionAbstract], position: Position,
                     language: Language = Language.default()) -> InterviewResult:
        return InterviewResult([self.evaluate(q, position, language) for q in questions])
