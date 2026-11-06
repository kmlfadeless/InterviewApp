from enum import Enum


class LlmModel(str, Enum):
    """The LLMs the candidate can choose on the start page. The value is the OpenRouter model ID.

    Every LLM call of an interview (job link, CV, questions, evaluation) goes to the chosen model.
    """

    GPT = "openai/gpt-6-luna"
    MISTRAL = "mistralai/mistral-large-4-0"
    CLAUDE = "anthropic/claude-sonnet-5.5"

    @classmethod
    def default(cls) -> "LlmModel":
        return cls.GPT

    @property
    def key(self) -> str:
        """Short lowercase name for widget keys and locale keys (`model.<key>_hint`)."""
        return self.name.lower()

    @property
    def title(self) -> str:
        """Product name: the same in every language."""
        return _TITLES[self]

    @property
    def vendor(self) -> str:
        return _VENDORS[self]


_TITLES = {LlmModel.GPT: "GPT-6 Luna", LlmModel.MISTRAL: "Mistral Large 4", LlmModel.CLAUDE: "Claude Sonnet 5.5"}
_VENDORS = {LlmModel.GPT: "OpenAI", LlmModel.MISTRAL: "Mistral AI", LlmModel.CLAUDE: "Anthropic"}
