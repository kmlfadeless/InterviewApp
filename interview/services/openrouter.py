import os
from typing import Any, Optional

from dotenv import load_dotenv
from openai import OpenAI

from interview.models.llm_model import LlmModel
from interview.services.usage_guard import UsageGuard

load_dotenv()


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


class OpenRouterConnector:
    """Thin wrapper around OpenRouter's OpenAI-compatible chat completions API.

    Every reply is capped at `max_tokens` (each service passes its own budget), and routing is restricted to endpoints
    no dearer than the model's standard price (`provider.max_price`). Together with an estimate of the prompt they give
    the reservation made against the visitor's and the app-wide daily limit first (with a `usage` guard). The output
    part is a true maximum; the prompt part is an estimate, not a guarantee (tokens are counted by the provider).
    Each request times out after `TIMEOUT` seconds (`LLM_TIMEOUT_SECONDS`, default 90) and the SDK never retries it
    by itself (`max_retries=0`), as on `main`: one reservation covers exactly one request. The services retry once
    themselves, each retry with its own reservation.
    """

    BASE_URL = "https://openrouter.ai/api/v1"
    DEFAULT_MODEL = LlmModel.default().value  # the model is chosen on the start page (`LlmModel`)
    DEFAULT_MAX_TOKENS = 2_000
    TIMEOUT = _env_int("LLM_TIMEOUT_SECONDS", 90)
    # USD per million tokens for a model outside `LlmModel` (scripts, tests): the dearest model's price.
    FALLBACK_PRICE = (max(m.price[0] for m in LlmModel), max(m.price[1] for m in LlmModel))

    def __init__(self, model: str = DEFAULT_MODEL, api_key: Optional[str] = None):
        self.model = model
        self._api_key = api_key or os.getenv("OPENROUTER_API_KEY")
        self._client: Optional[OpenAI] = None
        # Spending limit of the current visitor; set by the controller (None: no limit, e.g. in tests and scripts).
        self.usage: Optional[UsageGuard] = None

    @property
    def client(self) -> OpenAI:
        if self._client is None:
            if not self._api_key:
                raise RuntimeError("OPENROUTER_API_KEY is not set (expected in .env).")
            self._client = OpenAI(base_url=self.BASE_URL, api_key=self._api_key, timeout=self.TIMEOUT, max_retries=0)
        return self._client

    def price(self) -> tuple[float, float]:
        """The highest price accepted for the current model (USD per million prompt / completion tokens)."""
        try:
            return LlmModel(self.model).price
        except ValueError:
            return self.FALLBACK_PRICE

    def max_cost(self, system: str, user: str, max_tokens: int) -> float:
        """What a request is reserved: a generous prompt estimate (2 characters per token, also for Cyrillic, plus
        100) and the full `max_tokens`, both at the maximum price. The output part is a true maximum; the prompt part
        is only an estimate (the provider's tokenizer decides), so a request may cost more: `settle` then charges
        the difference."""
        prompt_price, completion_price = self.price()
        prompt_tokens = (len(system) + len(user)) // 2 + 100
        return (prompt_tokens * prompt_price + max_tokens * completion_price) / 1_000_000

    def _extra_body(self) -> dict[str, Any]:
        prompt_price, completion_price = self.price()
        return {"provider": {"max_price": {"prompt": prompt_price, "completion": completion_price}}}

    def complete(self, system: str, user: str, temperature: float = 1.0, max_tokens: Optional[int] = None) -> str:
        """Send a system + user message and return the assistant's text, at most `max_tokens` long (default
        `DEFAULT_MAX_TOKENS`). With a `usage` guard the request first reserves its estimated maximum cost (`max_cost`; refused
        with `UsageLimitError` when that could exceed a daily limit), and its actual cost then replaces the reservation."""
        max_tokens = max_tokens or self.DEFAULT_MAX_TOKENS
        reservation = self.usage.reserve(self.max_cost(system, user, max_tokens)) if self.usage else None
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=temperature,
                max_tokens=max_tokens,
                extra_body=self._extra_body(),
            )
        except Exception as exc:
            if reservation is not None:
                self.usage.settle(reservation, error=exc)
            raise
        if reservation is not None:
            self.usage.settle(reservation, cost=response_cost(response))
        return response.choices[0].message.content or ""


def response_cost(response: Any) -> Optional[float]:
    """The cost OpenRouter reports for a request, in USD (`usage.cost`), or None when it's missing."""
    cost = getattr(getattr(response, "usage", None), "cost", None)
    if isinstance(cost, bool):
        return None
    try:
        return float(cost) if cost is not None else None
    except (TypeError, ValueError):
        return None
