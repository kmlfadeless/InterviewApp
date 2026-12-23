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

    @property
    def price(self) -> tuple[float, float]:
        """Highest price accepted for the model, USD per million (prompt, completion) tokens: OpenRouter's standard
        price. Sent as `provider.max_price`, so no endpoint charges more per token than the spending reservation assumes
        (the number of prompt tokens is still an estimate)."""
        return _PRICES[self]


_TITLES = {LlmModel.GPT: "GPT-6 Luna", LlmModel.MISTRAL: "Mistral Large 4", LlmModel.CLAUDE: "Claude Sonnet 5.5"}
_VENDORS = {LlmModel.GPT: "OpenAI", LlmModel.MISTRAL: "Mistral AI", LlmModel.CLAUDE: "Anthropic"}
# OpenRouter standard prices, from the public model pages (December 2026); update together with the models. Endpoints
# above them (e.g. EU in-region or priority variants) are not used.
_PRICES = {LlmModel.GPT: (0.10, 0.50), LlmModel.MISTRAL: (0.70, 2.10), LlmModel.CLAUDE: (2.00, 10.00)}
