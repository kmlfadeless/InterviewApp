from enum import StrEnum


class LlmModel(StrEnum):
    """The LLMs the candidate can choose on the start page. The value is the OpenRouter model ID.

    Every LLM call of an interview (CV, questions, evaluation, summary) goes to the chosen model. All three are fast,
    inexpensive non-reasoning models with structured output and good German, Ukrainian and Russian, and each has a
    zero-data-retention endpoint on OpenRouter (see `OpenRouterConnector`): GPT-6 Luna via Azure, Claude Haiku 5.5 via
    Vertex/Bedrock, Mistral Small 4 via Mistral (EU).
    """

    GPT = "openai/gpt-6-luna"
    MISTRAL = "mistralai/mistral-small-2603"
    CLAUDE = "anthropic/claude-haiku-5.5"

    @classmethod
    def default(cls) -> LlmModel:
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
        """Highest price accepted for the model, USD per million (prompt, completion) tokens: the OpenRouter list price.
        Sent as `provider.max_price`, so no endpoint charges more per token than the spending reservation assumes
        (the number of prompt tokens is still an estimate)."""
        return _PRICES[self]


_TITLES = {LlmModel.GPT: "GPT-6 Luna", LlmModel.MISTRAL: "Mistral Small 4", LlmModel.CLAUDE: "Claude Haiku 5.5"}
_VENDORS = {LlmModel.GPT: "OpenAI", LlmModel.MISTRAL: "Mistral AI", LlmModel.CLAUDE: "Anthropic"}
# OpenRouter list prices (December 2026); update together with the models.
_PRICES = {LlmModel.GPT: (0.10, 0.50), LlmModel.MISTRAL: (0.15, 0.60), LlmModel.CLAUDE: (0.10, 0.50)}
