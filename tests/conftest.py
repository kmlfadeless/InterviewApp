"""Shared fakes: no test touches the network or the real OpenRouter API."""

from typing import Optional

import pytest

from interview.errors import CvMatchError
from interview.models import (
    AnswerLength,
    CandidateProfile,
    CodeSnippet,
    CvMatch,
    Evaluation,
    InterviewResult,
    InterviewSettings,
    InterviewSummary,
    Language,
    Position,
    QuestionCategory,
    QuestionChoice,
    QuestionText,
    Skill,
)


class FakeConnector:
    """Stands in for `OpenRouterConnector`: records calls, returns a canned reply (or raises)."""

    def __init__(self, reply: str = "", error: Optional[Exception] = None):
        self.reply = reply
        self.error = error
        self.calls: list[dict] = []

    def complete(self, system: str, user: str, temperature: float = 1.0, max_tokens: Optional[int] = None) -> str:
        self.calls.append({"system": system, "user": user, "temperature": temperature, "max_tokens": max_tokens})
        if self.error:
            raise self.error
        return self.reply


class FakeGenerator:
    """Stands in for `QuestionGenerator` in controller tests: as many questions per category as the settings say,
    "CV question 1?"… about the CV first, then "Question 1?"… (hard skills, code review, soft skills). Code-review
    questions come with code; in the super-easy mode every question is a single-choice question (option "A" right)."""

    def __init__(self, error: Optional[Exception] = None):
        self.error = error
        self.calls: list[tuple] = []

    def generate(
        self,
        position: Position,
        language: Language = Language.default(),
        profile: Optional[CandidateProfile] = None,
        settings: Optional[InterviewSettings] = None,
    ):
        self.calls.append((position, language, profile, settings))
        if self.error:
            raise self.error
        settings = settings or InterviewSettings()
        counts = settings.counts(has_cv=profile is not None)
        questions, number = [], 0
        for category, count in counts.items():
            for i in range(count):
                if category == QuestionCategory.CV:
                    text = f"CV question {i + 1}?"
                else:
                    number += 1
                    text = f"Question {number}?"
                snippet = CodeSnippet("x = 1", "python") if category == QuestionCategory.CODE_REVIEW else None
                if settings.answer_length.is_choice:
                    questions.append(QuestionChoice(text, ["A", "B", "C"], [0], category=category, snippet=snippet))
                else:
                    questions.append(QuestionText(text, category=category, snippet=snippet))
        return questions


class FakeEvaluator:
    """Stands in for `AnswerEvaluator`: scores every answer `score` and records the calls."""

    def __init__(self, score: int = 7):
        self.score = score
        self.calls: list[tuple] = []

    def evaluate_all(
        self,
        questions,
        position: Position,
        language: Language = Language.default(),
        profile: Optional[CandidateProfile] = None,
        answer_length: AnswerLength = AnswerLength.STANDARD,
    ) -> InterviewResult:
        self.calls.append((list(questions), position, language, profile, answer_length))
        return InterviewResult([Evaluation(q, self.score, f"Comment in {Language(language).value}") for q in questions])


class FakeSummarizer:
    """Stands in for `InterviewSummarizer`: returns a summary in the requested language (or raises) and records calls."""

    def __init__(self, error: Optional[Exception] = None):
        self.error = error
        self.calls: list[tuple] = []

    def summarize(
        self,
        result: InterviewResult,
        position: Position,
        language: Language = Language.default(),
        profile: Optional[CandidateProfile] = None,
        answer_length: AnswerLength = AnswerLength.STANDARD,
    ) -> InterviewSummary:
        self.calls.append((result, position, language, profile, answer_length))
        if self.error:
            raise self.error
        return InterviewSummary(language=Language(language), overview=f"Overview in {Language(language).value}")


class FakeCvMatcher:
    """Stands in for `CvMatcher`: returns `score` (approximate unless the position has posting details) or raises."""

    def __init__(self, score: int = 70, error: Optional[CvMatchError] = None):
        self.score = score
        self.error = error
        self.calls: list[tuple] = []

    def match(self, profile: CandidateProfile, position: Position, language: Language = Language.default()) -> CvMatch:
        self.calls.append((profile, position, language))
        if self.error:
            raise self.error
        return CvMatch(
            score=self.score,
            approximate=not position.has_details,
            language=Language(language),
            summary=f"Summary in {Language(language).value}",
        )


class FakeDetector:
    """Stands in for `PositionDetector`: returns `position` (in the requested language) or raises."""

    def __init__(self, position: Optional[Position] = None, error: Optional[Exception] = None):
        self.position = position
        self.error = error
        self.calls: list[tuple] = []

    def detect(self, raw_url: str, language: Language = Language.default(), client: str = "") -> Position:
        self.calls.append((raw_url, language))
        self.clients = getattr(self, "clients", []) + [client]
        if self.error:
            raise self.error
        position = self.position or Position(name="Backend Developer")
        return Position(
            name=position.name, source_url=raw_url, language=Language(language), tech_stack=list(position.tech_stack)
        )


class FakeCvAnalyzer:
    """Stands in for `CvAnalyzer`: returns a profile (in the requested language) or raises."""

    def __init__(self, error: Optional[Exception] = None):
        self.error = error
        self.calls: list[tuple] = []

    def analyze(self, pdf: bytes, language: Language = Language.default()) -> CandidateProfile:
        self.calls.append((pdf, language))
        if self.error:
            raise self.error
        return CandidateProfile(
            language=Language(language),
            cv_language="German",
            skills=[Skill("Python", "Expert, ~8 years")],
            tech_stack=["Python", "Django"],
        )


def make_pdf(text: str) -> bytes:
    """A minimal one-page PDF whose text layer contains `text` (ASCII), so tests need no PDF fixtures."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


@pytest.fixture
def fake_connector() -> FakeConnector:
    return FakeConnector()


@pytest.fixture(autouse=True)
def _no_api_key(monkeypatch):
    """Make sure nothing accidentally uses a real key from `.env` — nor the real usage store: with Upstash configured
    the tests would spend the production budgets and access-code attempts (in-memory store instead).
    No test may reach a job platform: the fetcher's DNS lookups fail unless a test fakes them."""
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "")
    from interview.services import web_page_fetcher

    def no_dns(*_args, **_kwargs):
        raise AssertionError("tests must not resolve real host names")

    monkeypatch.setattr(web_page_fetcher.socket, "getaddrinfo", no_dns)
    monkeypatch.setattr(web_page_fetcher, "LIMITER", web_page_fetcher.FetchLimiter())  # fresh rate limits per test
