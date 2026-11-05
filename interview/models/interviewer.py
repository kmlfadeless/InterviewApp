from typing import List

from interview.models.question import QuestionAbstract


class Interviewer:
    """Holds the questions of one interview and manages moving between them."""

    def __init__(self, questions: List[QuestionAbstract]):
        if not questions:
            raise ValueError("An interview needs at least one question.")
        self.questions = questions
        self.index = 0

    @property
    def count(self) -> int:
        return len(self.questions)

    @property
    def current(self) -> QuestionAbstract:
        return self.questions[self.index]

    @property
    def is_first(self) -> bool:
        return self.index == 0

    @property
    def is_last(self) -> bool:
        return self.index == self.count - 1

    def next(self) -> None:
        if not self.is_last:
            self.index += 1

    def back(self) -> None:
        if not self.is_first:
            self.index -= 1
