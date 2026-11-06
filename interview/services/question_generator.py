from pathlib import Path
from typing import Dict, List, Optional

from interview.models.candidate_profile import CandidateProfile
from interview.models.interview_settings import InterviewSettings
from interview.models.language import Language, render_prompt
from interview.models.position import Position
from interview.models.question import QuestionAbstract, QuestionCategory, QuestionText
from interview.services.llm_reply import clean_text, parse_json_object
from interview.services.openrouter import OpenRouterConnector

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"

# How each category is described to the LLM (the prompt file explains them in detail).
_CATEGORY_NAMES = {
    QuestionCategory.CV: "questions about the experience the candidate's CV claims",
    QuestionCategory.HARD: "hard-skill questions",
    QuestionCategory.SOFT: "soft-skill questions",
}


class QuestionGenerator:
    """Asks the LLM for all interview questions in one call: as many questions about the CV, hard skills and
    soft skills as the `InterviewSettings` say, scoped to the expected answer length.

    The questions come back in category order (CV, hard, soft), each tagged with its category.
    """

    INSTRUCTIONS_FILE = PROMPTS_DIR / "interviewer_system.md"
    ATTEMPTS = 2  # one retry when a category comes back short
    MAX_QUESTION_LENGTH = 600

    def __init__(self, connector: Optional[OpenRouterConnector] = None, instructions_file: Path = INSTRUCTIONS_FILE):
        self.connector = connector or OpenRouterConnector()
        self.instructions_file = instructions_file

    def system_prompt(self, language: Language = Language.default()) -> str:
        return render_prompt(self.instructions_file.read_text(encoding="utf-8"), language)

    @staticmethod
    def user_prompt(position: Position, settings: InterviewSettings,
                    profile: Optional[CandidateProfile] = None) -> str:
        counts = settings.counts(has_cv=profile is not None)
        parts = [position.describe()]
        if profile:
            parts.append(profile.describe())
        wanted = ", ".join(f"{count} {_CATEGORY_NAMES[category]} (\"{category.value}\")"
                           for category, count in counts.items())
        example = ", ".join(f'"{category.value}": ["..."]' for category in counts)
        parts += [
            f"Expected answer length: {settings.answer_length.prompt_hint}",
            f"Generate exactly: {wanted}.",
            "Respond ONLY with a JSON object with one array of question strings per category, no numbering, "
            f"no extra text: {{{example}}}",
        ]
        return "\n\n".join(parts)

    def generate(self, position: Position, language: Language = Language.default(),
                 profile: Optional[CandidateProfile] = None,
                 settings: Optional[InterviewSettings] = None) -> List[QuestionAbstract]:
        """Questions are always in `language`, even when the position text is in another one. Questions about the CV
        are only generated with a candidate `profile`; the profile also tailors the other questions to the candidate."""
        settings = settings or InterviewSettings()
        counts = settings.counts(has_cv=profile is not None)
        if not counts:
            raise ValueError("No questions were requested.")
        system, user = self.system_prompt(language), self.user_prompt(position, settings, profile)
        problem = ""
        for _ in range(self.ATTEMPTS):
            texts = self._parse(self.connector.complete(system, user))
            problem = "; ".join(f"{len(texts.get(c, []))} {c.value} questions, expected {n}"
                                for c, n in counts.items() if len(texts.get(c, [])) < n)
            if not problem:
                return [QuestionText(text, category=category)
                        for category, count in counts.items() for text in texts[category][:count]]
        raise RuntimeError(f"Model returned {problem}.")

    @classmethod
    def _parse(cls, reply: str) -> Dict[QuestionCategory, List[str]]:
        data = parse_json_object(reply)
        result: Dict[QuestionCategory, List[str]] = {}
        for category in QuestionCategory:
            raw = data.get(category.value)
            items = [clean_text(q, cls.MAX_QUESTION_LENGTH) for q in raw] if isinstance(raw, list) else []
            result[category] = [q for q in items if q]
        return result

