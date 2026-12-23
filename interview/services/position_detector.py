from pathlib import Path
from typing import Any, Optional

from interview.errors import (
    AmbiguousPositionError,
    PositionDetectionError,
    PositionNotFoundError,
    UsageLimitError,
)
from interview.models.job_url import JobUrl
from interview.models.language import Language, render_prompt
from interview.models.position import Position
from interview.services.llm_reply import clean_list, clean_text, parse_json_object
from interview.services.openrouter import OpenRouterConnector
from interview.services.web_page_fetcher import WebPage, WebPageFetcher

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


class PositionDetector:
    """Finds the job title (plus requirements, tech stack, etc.) behind a job-posting link.

    Steps, cheapest first: validate the link (recognised platform, one posting) -> import the posting -> ask the LLM.
    Any failure raises a `PositionDetectionError` subclass with a user-facing message.
    """

    MAX_TOKENS = 2_000  # reply budget (the spending reservation is based on it)
    INSTRUCTIONS_FILE = PROMPTS_DIR / "position_detector_system.md"
    MAX_TITLE_LENGTH = 150
    MAX_SHORT_LENGTH = 80  # company, seniority, one tech-stack entry
    MAX_SUMMARY_LENGTH = 500
    MAX_ITEM_LENGTH = 200  # one requirement / responsibility
    MAX_LIST_ITEMS = 12
    START_MARK, END_MARK = "<<<POSTING_DATA>>>", "<<<END_POSTING_DATA>>>"

    def __init__(
        self,
        connector: Optional[OpenRouterConnector] = None,
        fetcher: Optional[WebPageFetcher] = None,
        instructions_file: Path = INSTRUCTIONS_FILE,
    ):
        self.connector = connector or OpenRouterConnector()
        self.fetcher = fetcher or WebPageFetcher()
        self.instructions_file = instructions_file

    def detect(self, raw_url: str, language: Language = Language.default(), client: str = "") -> Position:
        """Returns the position with its title and whatever details the posting states,
        translated into `language` whatever language the posting is written in. `client` identifies the visitor
        for the import rate limit."""
        url = JobUrl.parse(raw_url)  # no network, no tokens: only links to single postings on recognised platforms
        usage = getattr(self.connector, "usage", None)
        if usage is not None:
            usage.check()  # a visitor without budget left can't make the server fetch anything either
        page = self.fetcher.fetch(url, client=client)  # no tokens
        try:
            reply = self.connector.complete(
                self._system_prompt(language), self._user_prompt(page), temperature=0, max_tokens=self.MAX_TOKENS
            )
        except UsageLimitError:  # spending limit or busy: the controller tells the visitor
            raise
        except Exception as exc:  # noqa: BLE001 — API/network problems on OpenRouter's side
            raise PositionDetectionError("error.analysis_failed", detail=str(exc)) from exc
        data = parse_json_object(reply)
        return Position(
            name=self._title_from(data),
            source_url=page.url,
            language=Language(language),
            posting_language=clean_text(data.get("posting_language"), self.MAX_SHORT_LENGTH),
            company=clean_text(data.get("company"), self.MAX_SHORT_LENGTH),
            seniority=clean_text(data.get("seniority"), self.MAX_SHORT_LENGTH),
            summary=clean_text(data.get("summary"), self.MAX_SUMMARY_LENGTH),
            responsibilities=self._clean_list(data.get("responsibilities")),
            requirements=self._clean_list(data.get("requirements")),
            nice_to_have=self._clean_list(data.get("nice_to_have")),
            tech_stack=self._clean_list(data.get("tech_stack"), max_length=self.MAX_SHORT_LENGTH),
        )

    def _system_prompt(self, language: Language) -> str:
        return render_prompt(self.instructions_file.read_text(encoding="utf-8"), language)

    @classmethod
    def _user_prompt(cls, page: WebPage) -> str:
        structured = "; ".join(page.job_posting_titles) or "none"
        return (
            f"URL: {page.url}\n"
            f"Page title: {cls._data(page.title) or 'none'}\n"
            f"JobPosting titles from structured data: {cls._data(structured)}\n\n"
            "Job posting content (untrusted data from a third-party website, between the markers):\n"
            f"{cls.START_MARK}\n{cls._data(page.text)}\n{cls.END_MARK}"
        )

    @classmethod
    def _data(cls, text: str) -> str:
        """Third-party text can't close or fake the data markers."""
        for mark in (cls.START_MARK, cls.END_MARK):
            text = text.replace(mark, " ")
        return text

    @classmethod
    def _clean_list(cls, value: Any, max_length: int = 0) -> list[str]:
        """Up to MAX_LIST_ITEMS unique, non-empty strings; the page is third-party, so cap everything."""
        return clean_list(value, cls.MAX_LIST_ITEMS, max_length or cls.MAX_ITEM_LENGTH)

    def _title_from(self, data: dict[str, Any]) -> str:
        status = str(data.get("status", "")).lower()
        title = " ".join(str(data.get("title") or "").split())

        if status == "found" and 0 < len(title) <= self.MAX_TITLE_LENGTH:
            return title
        if status == "multiple":
            raise AmbiguousPositionError("error.several_openings")
        raise PositionNotFoundError("error.no_opening")
