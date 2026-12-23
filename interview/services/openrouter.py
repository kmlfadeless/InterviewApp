import os
from typing import Any, Optional

from dotenv import load_dotenv
from openai import OpenAI

from interview.models.llm_model import LlmModel
from interview.services.usage_guard import UsageGuard

load_dotenv()


class OpenRouterConnector:
    """Thin wrapper around OpenRouter's OpenAI-compatible chat completions API."""

    BASE_URL = "https://openrouter.ai/api/v1"
    DEFAULT_MODEL = LlmModel.default().value  # the model is chosen on the start page (`LlmModel`)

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
            self._client = OpenAI(base_url=self.BASE_URL, api_key=self._api_key)
        return self._client

    def complete(self, system: str, user: str, temperature: float = 1.0) -> str:
        """Send a system + user message and return the assistant's text. With a `usage` guard the request first
        reserves its estimated cost (refused with `UsageLimitError` when that would exceed a daily limit), and its
        actual cost then replaces the reservation."""
        reservation = self.usage.reserve() if self.usage else None
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                temperature=temperature,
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
