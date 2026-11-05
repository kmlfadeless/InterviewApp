from enum import Enum


class Language(str, Enum):
    """Languages the app can work in. The value is the English name used inside LLM prompts.

    The app language drives both the UI texts (`locales/<code>.json`) and everything sent to and
    produced by the LLM (job details, questions), whatever language the job posting is written in.
    """

    ENGLISH = "English"
    GERMAN = "German"
    UKRAINIAN = "Ukrainian"
    RUSSIAN = "Russian"

    @classmethod
    def default(cls) -> "Language":
        return cls.ENGLISH

    @property
    def code(self) -> str:
        """ISO 639-1 code; also the name of the locale file."""
        return _CODES[self]

    @property
    def native_name(self) -> str:
        """The language's name in itself — what a speaker looks for in a switcher."""
        return _NATIVE_NAMES[self]


_CODES = {Language.ENGLISH: "en", Language.GERMAN: "de", Language.UKRAINIAN: "uk", Language.RUSSIAN: "ru"}
_NATIVE_NAMES = {
    Language.ENGLISH: "English",
    Language.GERMAN: "Deutsch",
    Language.UKRAINIAN: "Українська",
    Language.RUSSIAN: "Русский",
}


def render_prompt(template: str, language: Language) -> str:
    """Fills the `{language}` placeholder of a prompt file (plain replace: prompts contain JSON braces)."""
    return template.replace("{language}", Language(language).value)
