import json
import re
from pathlib import Path
from typing import List, Optional

from interview.models.candidate_profile import CandidateProfile
from interview.models.language import Language, render_prompt
from interview.models.position import Position
from interview.models.question import QuestionAbstract, QuestionText
from interview.services.openrouter import OpenRouterConnector

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


class QuestionGenerator:
    """Asks the LLM for interview questions tailored to a position."""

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

    def system_prompt(self, language: Language = Language.default()) -> str:
        return render_prompt(self.instructions_file.read_text(encoding="utf-8"), language)

    @property
    def min_cv_questions(self) -> int:
        """With a CV, at least half of the questions (rounded up) are about the candidate's own experience."""
        return (self.count + 1) // 2

    def user_prompt(self, position: Position, profile: Optional[CandidateProfile] = None) -> str:
        parts = [position.describe()]
        if profile:
            parts += [
                profile.describe(),
                f"At least {self.min_cv_questions} of the {self.count} questions must be about the experience "
                f"stated in the CV; the others may cover requirements of the position that the CV doesn't show.",
            ]
        parts.append(
            f"Generate {self.count} interview questions. Respond ONLY with a JSON array of "
            f"{self.count} strings, no numbering, no extra text."
        )
        return "\n\n".join(parts)

    def generate(self, position: Position, language: Language = Language.default(),
                 profile: Optional[CandidateProfile] = None) -> List[QuestionAbstract]:
        """Questions are always in `language`, even when the position text is in another one.
        With a candidate `profile` (from the CV) the questions are tailored to the candidate too."""
        text = self.connector.complete(self.system_prompt(language), self.user_prompt(position, profile))
        texts = self._parse(text)
        if len(texts) < self.count:
            raise RuntimeError(f"Model returned {len(texts)} questions, expected {self.count}.")
        return [QuestionText(t) for t in texts[: self.count]]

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
