import json
import re
from pathlib import Path
from typing import List, Optional

from interview.openrouter import OpenRouterConnector
from interview.position import Position
from interview.question import QuestionAbstract, QuestionText

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"


class Interviewer:
    """Runs an interview: generates the questions and manages moving between them."""

    DEFAULT_COUNT = 10
    INSTRUCTIONS_FILE = PROMPTS_DIR / "interviewer_system.md"

    def __init__(
        self,
        connector: Optional[OpenRouterConnector] = None,
        count: int = DEFAULT_COUNT,
        instructions_file: Path = INSTRUCTIONS_FILE,
    ):
        self.connector = connector or OpenRouterConnector()
        self.count = count
        self.instructions_file = instructions_file
        self.questions: List[QuestionAbstract] = []
        self.index = 0

    # ---------- generation ----------

    def system_prompt(self) -> str:
        return self.instructions_file.read_text(encoding="utf-8")

    def user_prompt(self, position: Position) -> str:
        return (
            f"{position.describe()}\n\n"
            f"Generate {self.count} interview questions. Respond ONLY with a JSON array of "
            f"{self.count} strings, no numbering, no extra text."
        )

    def prepare(self, position: Position) -> None:
        """Ask the LLM for questions for `position` and reset navigation."""
        text = self.connector.complete(self.system_prompt(), self.user_prompt(position))
        texts = self._parse(text)
        if len(texts) < self.count:
            raise RuntimeError(f"Model returned {len(texts)} questions, expected {self.count}.")
        self.questions = [QuestionText(t) for t in texts[: self.count]]
        self.index = 0

    @staticmethod
    def _parse(text: str) -> List[str]:
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if match:
            try:
                return [str(q).strip() for q in json.loads(match.group(0)) if str(q).strip()]
            except json.JSONDecodeError:
                pass
        # Fallback: one question per line, strip leading numbering/bullets.
        lines = (re.sub(r"^\s*(\d+[.)]|[-*])\s*", "", ln).strip() for ln in text.splitlines())
        return [ln for ln in lines if ln]

    # ---------- navigation ----------

    @property
    def current(self) -> QuestionAbstract:
        return self.questions[self.index]

    @property
    def is_first(self) -> bool:
        return self.index == 0

    @property
    def is_last(self) -> bool:
        return self.index == len(self.questions) - 1

    def next(self) -> None:
        if not self.is_last:
            self.index += 1

    def back(self) -> None:
        if not self.is_first:
            self.index -= 1
