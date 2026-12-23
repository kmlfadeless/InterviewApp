import logging
import os
import threading
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

from interview.errors import BusyError
from interview.models.llm_model import LlmModel
from interview.services.usage_guard import UsageGuard

load_dotenv()

log = logging.getLogger(__name__)


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _env_flag(name: str, default: bool) -> bool:
    return os.getenv(name, "true" if default else "false").strip().lower() in ("1", "true", "yes", "on")


class OpenRouterConnector:
    """Thin wrapper around OpenRouter's OpenAI-compatible chat completions API.

    Bounded on every side: at most `max_tokens` per reply, a request timeout, no hidden SDK retries (the services
    retry once themselves), at most `MAX_CONCURRENT` requests per process, and each request reserves its estimated
    maximum cost against the visitor's and the app-wide daily limit first (`UsageGuard.reserve`). Routing is restricted to
    zero-data-retention endpoints that don't collect data (`OPENROUTER_ZDR`, default on), without reasoning, and never
    above the model's list price (`provider.max_price`). The output part of the reservation is then a true maximum;
    the prompt part is an estimate, not a guaranteed maximum (the provider's tokenizer decides).
    """

    BASE_URL = "https://openrouter.ai/api/v1"
    DEFAULT_MODEL = LlmModel.default().value  # the model is chosen on the start page (`LlmModel`)
    DEFAULT_MAX_TOKENS = 2_000
    TIMEOUT = _env_int("LLM_TIMEOUT_SECONDS", 90)
    MAX_CONCURRENT = _env_int("LLM_MAX_CONCURRENT_REQUESTS", 8)
    QUEUE_WAIT = 60  # seconds a request waits for a free slot before it is refused as busy
    FALLBACK_PRICE = (1.0, 5.0)  # USD per million tokens for a model outside `LlmModel` (scripts, tests)
    _slots = threading.BoundedSemaphore(MAX_CONCURRENT)

    def __init__(self, model: str = DEFAULT_MODEL, api_key: str | None = None):
        self.model = model
        self._api_key = api_key or os.getenv("OPENROUTER_API_KEY")
        self._client: OpenAI | None = None
        self.zero_data_retention = _env_flag("OPENROUTER_ZDR", True)
        # Spending limit of the current visitor; set by the controller (None: no limit, e.g. in tests and scripts).
        self.usage: UsageGuard | None = None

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
        provider: dict[str, Any] = {"max_price": {"prompt": prompt_price, "completion": completion_price}}
        if self.zero_data_retention:
            provider.update(zdr=True, data_collection="deny")
        return {"provider": provider, "reasoning": {"effort": "none"}}

    def complete(self, system: str, user: str, temperature: float = 1.0, max_tokens: int | None = None) -> str:
        """Send a system + user message and return the assistant's text. With a `usage` guard the request is refused
        once it could exceed today's limit (`UsageLimitError`), and its actual cost replaces the reservation."""
        max_tokens = max_tokens or self.DEFAULT_MAX_TOKENS
        if not self._slots.acquire(timeout=self.QUEUE_WAIT):
            raise BusyError("usage.server_busy")
        try:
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
        finally:
            self._slots.release()


def response_cost(response: Any) -> float | None:
    """The cost OpenRouter reports for a request, in USD (`usage.cost`), or None when it's missing."""
    cost = getattr(getattr(response, "usage", None), "cost", None)
    if isinstance(cost, bool):
        return None
    try:
        return float(cost) if cost is not None else None
    except TypeError, ValueError:
        return None
