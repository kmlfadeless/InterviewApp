import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

from interview.errors import (
    CHECK_LINK_HINT,
    AmbiguousPositionError,
    PositionDetectionError,
    PositionNotFoundError,
)
from interview.models.job_url import JobUrl
from interview.models.language import Language, render_prompt
from interview.models.position import Position
from interview.services.openrouter import OpenRouterConnector
from interview.services.web_page_fetcher import WebPage, WebPageFetcher

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


class PositionDetector:
    """Finds the job title (plus requirements, tech stack, etc.) behind a job-posting link.

    Steps, cheapest first: validate the URL format -> download the page -> ask the LLM.
    Any failure raises a `PositionDetectionError` subclass with a user-facing message.
    """

    INSTRUCTIONS_FILE = PROMPTS_DIR / "position_detector_system.md"
    MAX_TITLE_LENGTH = 150
    MAX_SHORT_LENGTH = 80  # company, seniority, one tech-stack entry
    MAX_SUMMARY_LENGTH = 500
    MAX_ITEM_LENGTH = 200  # one requirement / responsibility
    MAX_LIST_ITEMS = 12

    def __init__(
        self,
        connector: Optional[OpenRouterConnector] = None,
        fetcher: Optional[WebPageFetcher] = None,
        instructions_file: Path = INSTRUCTIONS_FILE,
    ):
        self.connector = connector or OpenRouterConnector()
        self.fetcher = fetcher or WebPageFetcher()
        self.instructions_file = instructions_file

    def detect(self, raw_url: str, language: Language = Language.default()) -> Position:
        """Returns the position with its title and whatever details the posting states,
        translated into `language` whatever language the posting is written in."""
        url = JobUrl.parse(raw_url)  # no network, no tokens
        page = self.fetcher.fetch(url)  # no tokens
        try:
            reply = self.connector.complete(self._system_prompt(language), self._user_prompt(page), temperature=0)
        except Exception as exc:  # noqa: BLE001 — API/network problems on OpenRouter's side
            raise PositionDetectionError(f"Could not analyse the page right now ({exc}). Please try again.") from exc
        data = self._parse_reply(reply)
        return Position(
            name=self._title_from(data),
            source_url=page.url,
            language=Language(language),
            posting_language=self._clean_text(data.get("posting_language"), self.MAX_SHORT_LENGTH),
            company=self._clean_text(data.get("company"), self.MAX_SHORT_LENGTH),
            seniority=self._clean_text(data.get("seniority"), self.MAX_SHORT_LENGTH),
            summary=self._clean_text(data.get("summary"), self.MAX_SUMMARY_LENGTH),
            responsibilities=self._clean_list(data.get("responsibilities")),
            requirements=self._clean_list(data.get("requirements")),
            nice_to_have=self._clean_list(data.get("nice_to_have")),
            tech_stack=self._clean_list(data.get("tech_stack"), max_length=self.MAX_SHORT_LENGTH),
        )

    def _system_prompt(self, language: Language) -> str:
        return render_prompt(self.instructions_file.read_text(encoding="utf-8"), language)

    @staticmethod
    def _user_prompt(page: WebPage) -> str:
        structured = "; ".join(page.job_posting_titles) or "none"
        return (
            f"URL: {page.url}\n"
            f"HTML title: {page.title or 'none'}\n"
            f"JobPosting titles from structured data: {structured}\n\n"
            f"Visible page text:\n{page.text}"
        )

    @staticmethod
    def _parse_reply(reply: str) -> Dict[str, Any]:
        match = re.search(r"\{.*\}", reply, re.DOTALL)
        try:
            data = json.loads(match.group(0)) if match else {}
        except json.JSONDecodeError:
            data = {}
        return data if isinstance(data, dict) else {}

    @staticmethod
    def _clean_text(value: Any, max_length: int) -> Optional[str]:
        """Single-line string or None; over-long values are dropped (likely garbage), not cut."""
        if not isinstance(value, str):
            return None
        text = " ".join(value.split())
        return text if 0 < len(text) <= max_length else None

    @classmethod
    def _clean_list(cls, value: Any, max_length: int = 0) -> List[str]:
        """Up to MAX_LIST_ITEMS unique, non-empty strings; the page is third-party, so cap everything."""
        if not isinstance(value, list):
            return []
        items: List[str] = []
        for raw in value:
            text = cls._clean_text(raw, max_length or cls.MAX_ITEM_LENGTH)
            if text and text.lower() not in (i.lower() for i in items):
                items.append(text)
            if len(items) == cls.MAX_LIST_ITEMS:
                break
        return items

    def _title_from(self, data: Dict[str, Any]) -> str:
        status = str(data.get("status", "")).lower()
        title = " ".join(str(data.get("title") or "").split())

        if status == "found" and 0 < len(title) <= self.MAX_TITLE_LENGTH:
            return title
        if status == "multiple":
            raise AmbiguousPositionError(
                "This page lists several job openings, so we can't tell which one you mean. "
                "Please paste the link to the specific job posting."
            )
        raise PositionNotFoundError(f"No job opening was found on this page. {CHECK_LINK_HINT}")
