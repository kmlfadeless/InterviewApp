from pathlib import Path
from typing import Any, Optional

from interview.errors import CvMatchError
from interview.models.candidate_profile import CandidateProfile
from interview.models.cv_match import CvMatch
from interview.models.language import Language, render_prompt
from interview.models.position import Position
from interview.services.llm_reply import clean_text, parse_json_object
from interview.services.openrouter import OpenRouterConnector

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


class CvMatcher:
    """Quick estimate (one LLM call) of how well an analysed CV matches a position, 0..100.

    With a position detected from a job posting the estimate uses the posting's details; with only a
    hand-typed title it is marked `approximate`. Nothing can be compared to a general interview (no title).
    Any failure raises `CvMatchError` with a user-facing message.
    """

    INSTRUCTIONS_FILE = PROMPTS_DIR / "cv_matcher_system.md"
    MAX_SUMMARY_LENGTH = 600

    def __init__(self, connector: Optional[OpenRouterConnector] = None, instructions_file: Path = INSTRUCTIONS_FILE):
        self.connector = connector or OpenRouterConnector()
        self.instructions_file = instructions_file

    @staticmethod
    def is_approximate(position: Position) -> bool:
        return not position.has_details

    @staticmethod
    def user_prompt(profile: CandidateProfile, position: Position) -> str:
        parts = ["Rate how well this CV matches the position.", position.describe(),
                 profile.describe(with_questions=False)]
        if CvMatcher.is_approximate(position):
            parts.append("Only the job title is known: infer its typical requirements and score conservatively.")
        return "\n\n".join(parts)

    def match(self, profile: CandidateProfile, position: Position, language: Language = Language.default()) -> CvMatch:
        if position.is_general:
            raise ValueError("A general interview has no position to match the CV against.")
        system = render_prompt(self.instructions_file.read_text(encoding="utf-8"), language)
        try:
            reply = self.connector.complete(system, self.user_prompt(profile, position), temperature=0)
        except Exception as exc:  # noqa: BLE001 — API/network problems on OpenRouter's side
            raise CvMatchError("error.cv_match_failed", detail=str(exc)) from exc
        data = parse_json_object(reply)
        score = self._score(data.get("score"))
        if score is None:
            raise CvMatchError("error.cv_match_failed", detail="no score in the reply")
        return CvMatch(score=score, approximate=self.is_approximate(position), language=Language(language),
                       summary=clean_text(data.get("summary"), self.MAX_SUMMARY_LENGTH))

    @staticmethod
    def _score(value: Any) -> Optional[int]:
        if isinstance(value, bool):
            return None
        try:
            score = round(float(value))
        except (TypeError, ValueError, OverflowError):
            return None
        return min(max(score, 0), CvMatch.MAX_SCORE)
