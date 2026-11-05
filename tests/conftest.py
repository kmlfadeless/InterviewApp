"""Shared fakes: no test touches the network or the real OpenRouter API."""

from typing import List, Optional

import pytest

from interview.models import Language, Position, QuestionText


class FakeConnector:
    """Stands in for `OpenRouterConnector`: records calls, returns a canned reply (or raises)."""

    def __init__(self, reply: str = "", error: Optional[Exception] = None):
        self.reply = reply
        self.error = error
        self.calls: List[dict] = []

    def complete(self, system: str, user: str, temperature: float = 1.0) -> str:
        self.calls.append({"system": system, "user": user, "temperature": temperature})
        if self.error:
            raise self.error
        return self.reply


class FakeGenerator:
    """Stands in for `QuestionGenerator` in controller tests."""

    def __init__(self, count: int = 3, error: Optional[Exception] = None):
        self.count = count
        self.error = error
        self.calls: List[tuple] = []

    def generate(self, position: Position, language: Language = Language.default()):
        self.calls.append((position, language))
        if self.error:
            raise self.error
        return [QuestionText(f"Question {i + 1}?") for i in range(self.count)]


class FakeDetector:
    """Stands in for `PositionDetector`: returns `position` (in the requested language) or raises."""

    def __init__(self, position: Optional[Position] = None, error: Optional[Exception] = None):
        self.position = position
        self.error = error
        self.calls: List[tuple] = []

    def detect(self, raw_url: str, language: Language = Language.default()) -> Position:
        self.calls.append((raw_url, language))
        if self.error:
            raise self.error
        position = self.position or Position(name="Backend Developer")
        return Position(name=position.name, source_url=raw_url, language=Language(language),
                        tech_stack=list(position.tech_stack))


@pytest.fixture
def fake_connector() -> FakeConnector:
    return FakeConnector()


@pytest.fixture(autouse=True)
def _no_api_key(monkeypatch):
    """Make sure nothing accidentally uses a real key from `.env`."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
