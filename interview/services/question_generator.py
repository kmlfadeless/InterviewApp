from pathlib import Path
from typing import Any, Optional

from interview.models.candidate_profile import CandidateProfile
from interview.models.interview_settings import InterviewSettings
from interview.models.language import Language, render_prompt
from interview.models.position import Position
from interview.models.question import CodeSnippet, QuestionAbstract, QuestionCategory, QuestionChoice, QuestionText
from interview.services.llm_reply import clean_list, clean_text, parse_json_object
from interview.services.openrouter import OpenRouterConnector

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"

# How each category is described to the LLM (the prompt file explains them in detail).
_CATEGORY_NAMES = {
    QuestionCategory.CV: "questions about the experience the candidate's CV claims",
    QuestionCategory.HARD: "hard-skill questions",
    QuestionCategory.CODE_REVIEW: "code-review questions",
    QuestionCategory.SOFT: "soft-skill questions",
}


class QuestionGenerator:
    """Asks the LLM for all interview questions in one call: as many questions about the CV, hard skills, code
    review and soft skills as the `InterviewSettings` say, scoped to the expected answer length.

    The questions come back in category order (CV, hard, code review, soft), each tagged with its category.
    Free-text questions are `QuestionText`; in the super-easy mode every question is a `QuestionChoice`.
    Code-review questions carry the code to review (`CodeSnippet`). A malformed question is dropped; when a category
    is short of questions after that, the call is retried once.
    """

    INSTRUCTIONS_FILE = PROMPTS_DIR / "interviewer_system.md"
    ATTEMPTS = 2  # one retry when a category comes back short
    TOKENS_PER_QUESTION = 400  # a code-review question with its snippet and hidden reference points, or 4 options
    MAX_TOKENS = 16_000
    MAX_QUESTION_LENGTH = 600
    MAX_OPTION_LENGTH = 300
    MAX_EXPLANATION_LENGTH = 1000
    MAX_LANGUAGE_LENGTH = 30
    MAX_CODE_LENGTH = 4000
    MAX_CODE_LINES = 80
    MAX_REFERENCE_ITEMS = 10

    def __init__(self, connector: Optional[OpenRouterConnector] = None, instructions_file: Path = INSTRUCTIONS_FILE):
        self.connector = connector or OpenRouterConnector()
        self.instructions_file = instructions_file

    def system_prompt(self, language: Language = Language.default()) -> str:
        return render_prompt(self.instructions_file.read_text(encoding="utf-8"), language)

    @staticmethod
    def user_prompt(position: Position, settings: InterviewSettings, profile: Optional[CandidateProfile] = None) -> str:
        counts = settings.counts(has_cv=profile is not None)
        parts = [position.describe()]
        if profile:
            parts.append(profile.describe())
        wanted = ", ".join(
            f'{count} {_CATEGORY_NAMES[category]} ("{category.value}")' for category, count in counts.items()
        )
        answer_format = "multiple-choice" if settings.answer_length.is_choice else "free-text"
        example = ", ".join(f'"{category.value}": [...]' for category in counts)
        parts += [
            f"Expected answers: {settings.answer_length.prompt_hint}",
            f"Generate exactly: {wanted}.",
            f"Use the {answer_format} format for every question. Respond ONLY with a JSON object with one array of "
            f"question objects per category, no extra text: {{{example}}}",
        ]
        return "\n\n".join(parts)

    @classmethod
    def max_tokens(cls, questions: int) -> int:
        """Reply budget: enough for every requested question, capped (the reservation is based on it)."""
        return min(1_000 + cls.TOKENS_PER_QUESTION * questions, cls.MAX_TOKENS)

    def generate(
        self,
        position: Position,
        language: Language = Language.default(),
        profile: Optional[CandidateProfile] = None,
        settings: Optional[InterviewSettings] = None,
    ) -> list[QuestionAbstract]:
        """Questions are always in `language`, even when the position text is in another one. Questions about the CV
        are only generated with a candidate `profile`; the profile also tailors the other questions to the candidate."""
        settings = settings or InterviewSettings()
        counts = settings.counts(has_cv=profile is not None)
        if not counts:
            raise ValueError("No questions were requested.")
        choice = settings.answer_length.is_choice
        system, user = self.system_prompt(language), self.user_prompt(position, settings, profile)
        problem = ""
        for _ in range(self.ATTEMPTS):
            reply = self.connector.complete(system, user, max_tokens=self.max_tokens(sum(counts.values())))
            questions = self._parse(reply, choice)
            problem = "; ".join(
                f"{len(questions[c])} {c.value} questions, expected {n}"
                for c, n in counts.items()
                if len(questions[c]) < n
            )
            if not problem:
                return [question for category, count in counts.items() for question in questions[category][:count]]
        raise RuntimeError(f"Model returned {problem}.")

    # ---------- parsing ----------

    @classmethod
    def _parse(cls, reply: str, choice: bool) -> dict[QuestionCategory, list[QuestionAbstract]]:
        data = parse_json_object(reply)
        result: dict[QuestionCategory, list[QuestionAbstract]] = {}
        for category in QuestionCategory:
            raw = data.get(category.value)
            items = (cls._question(item, category, choice) for item in (raw if isinstance(raw, list) else []))
            result[category] = [q for q in items if q]
        return result

    @classmethod
    def _question(cls, raw: Any, category: QuestionCategory, choice: bool) -> Optional[QuestionAbstract]:
        """One question object of the reply, or None when it is unusable."""
        if isinstance(raw, str) and not choice and category != QuestionCategory.CODE_REVIEW:
            raw = {"question": raw}  # tolerated: a bare question string
        if not isinstance(raw, dict):
            return None
        text = clean_text(raw.get("question"), cls.MAX_QUESTION_LENGTH)
        snippet = cls._snippet(raw) if category == QuestionCategory.CODE_REVIEW else None
        if not text or (category == QuestionCategory.CODE_REVIEW and not snippet):
            return None
        if not choice:
            reference = clean_list(raw.get("issues"), cls.MAX_REFERENCE_ITEMS, cls.MAX_OPTION_LENGTH)
            return QuestionText(text, category=category, snippet=snippet, reference=reference)
        return cls._choice(raw, text, category, snippet)

    @classmethod
    def _choice(
        cls, raw: dict[str, Any], text: str, category: QuestionCategory, snippet: Optional[CodeSnippet]
    ) -> Optional[QuestionChoice]:
        options = raw.get("options")
        correct = raw.get("correct")
        if not isinstance(options, list) or not isinstance(correct, list):
            return None
        # Options are kept exactly as given (no dropping or merging): the correct indices point into this list.
        cleaned = [clean_text(option, cls.MAX_OPTION_LENGTH) for option in options]
        if not all(cleaned) or len({o.lower() for o in cleaned}) != len(cleaned):
            return None
        if any(not isinstance(i, int) or isinstance(i, bool) for i in correct):
            return None
        try:
            return QuestionChoice(
                text,
                cleaned,
                correct,
                multiple=raw.get("multiple") is True or len(set(correct)) > 1,
                explanation=clean_text(raw.get("explanation"), cls.MAX_EXPLANATION_LENGTH),
                category=category,
                snippet=snippet,
            )
        except ValueError:
            return None

    @classmethod
    def _snippet(cls, raw: dict[str, Any]) -> Optional[CodeSnippet]:
        """The code to review: line breaks and indentation kept, trailing blanks and surrounding empty lines dropped."""
        code = raw.get("code")
        if not isinstance(code, str):
            return None
        lines = [line.rstrip() for line in code.replace("\r\n", "\n").replace("\t", "    ").split("\n")]
        code = "\n".join(lines).strip("\n")
        if not code.strip() or len(code) > cls.MAX_CODE_LENGTH or len(lines) > cls.MAX_CODE_LINES:
            return None
        return CodeSnippet(code, clean_text(raw.get("language"), cls.MAX_LANGUAGE_LENGTH) or "")
