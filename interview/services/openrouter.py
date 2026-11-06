import os
from typing import Optional

from dotenv import load_dotenv
from openai import OpenAI

from interview.models.llm_model import LlmModel

load_dotenv()


class OpenRouterConnector:
    """Thin wrapper around OpenRouter's OpenAI-compatible chat completions API."""

    BASE_URL = "https://openrouter.ai/api/v1"
    DEFAULT_MODEL = LlmModel.default().value  # the model is chosen on the start page (`LlmModel`)

    def __init__(self, model: str = DEFAULT_MODEL, api_key: Optional[str] = None):
        self.model = model
        self._api_key = api_key or os.getenv("OPENROUTER_API_KEY")
        self._client: Optional[OpenAI] = None

    @property
    def client(self) -> OpenAI:
        if self._client is None:
            if not self._api_key:
                raise RuntimeError("OPENROUTER_API_KEY is not set (expected in .env).")
            self._client = OpenAI(base_url=self.BASE_URL, api_key=self._api_key)
        return self._client

    def complete(self, system: str, user: str, temperature: float = 1.0) -> str:
        """Send a system + user message and return the assistant's text."""
        response = self.client.chat.completions.create(
            model=self.model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=temperature,
        )
        return response.choices[0].message.content or ""
