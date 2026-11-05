from enum import Enum


class Language(str, Enum):
    """Languages the app can work in. The value is the English name used inside LLM prompts.

    Everything sent to and produced by the LLM (job details, questions) is in the app language,
    whatever language the job posting itself was written in.
    """

    ENGLISH = "English"
    GERMAN = "German"

    @classmethod
    def default(cls) -> "Language":
        return cls.ENGLISH


def render_prompt(template: str, language: Language) -> str:
    """Fills the `{language}` placeholder of a prompt file (plain replace: prompts contain JSON braces)."""
    return template.replace("{language}", Language(language).value)
