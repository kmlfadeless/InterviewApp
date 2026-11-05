from pathlib import Path
from typing import Any, List, Optional

from interview.errors import CvAnalysisError
from interview.models.candidate_profile import CandidateProfile, Skill
from interview.models.language import Language, render_prompt
from interview.services.llm_reply import clean_list, clean_text, parse_json_object
from interview.services.openrouter import OpenRouterConnector
from interview.services.pdf_text import extract_pdf_text

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "prompts"


class CvAnalyzer:
    """Turns an uploaded PDF CV into a `CandidateProfile`: key skills with experience levels,
    tech stack, red flags and the most important questions about the CV.

    Steps, cheapest first: read the PDF text locally -> ask the LLM.
    Any failure raises `CvAnalysisError` with a user-facing message.
    """

    INSTRUCTIONS_FILE = PROMPTS_DIR / "cv_analyzer_system.md"
    QUESTION_COUNT = 2
    MAX_SHORT_LENGTH = 80  # language, skill name, skill level, tech-stack entry
    MAX_SUMMARY_LENGTH = 500
    MAX_ITEM_LENGTH = 300  # red flag, question
    MAX_SKILLS = 10
    MAX_TECH = 15
    MAX_RED_FLAGS = 8

    def __init__(self, connector: Optional[OpenRouterConnector] = None, instructions_file: Path = INSTRUCTIONS_FILE):
        self.connector = connector or OpenRouterConnector()
        self.instructions_file = instructions_file

    def analyze(self, pdf: bytes, language: Language = Language.default()) -> CandidateProfile:
        """Everything in the profile is written in `language`, whatever language the CV is in."""
        text = extract_pdf_text(pdf)  # no tokens
        system = render_prompt(self.instructions_file.read_text(encoding="utf-8"), language)
        try:
            reply = self.connector.complete(system, f"CV text:\n{text}", temperature=0)
        except Exception as exc:  # noqa: BLE001 — API/network problems on OpenRouter's side
            raise CvAnalysisError("error.cv_analysis_failed", detail=str(exc)) from exc

        data = parse_json_object(reply)
        if str(data.get("status", "")).lower() != "cv":
            raise CvAnalysisError("error.cv_not_a_cv")
        questions = clean_list(data.get("questions"), self.QUESTION_COUNT, self.MAX_ITEM_LENGTH)
        if not questions:
            raise CvAnalysisError("error.cv_analysis_failed", detail="no questions in the reply")
        return CandidateProfile(
            language=Language(language),
            cv_language=clean_text(data.get("cv_language"), self.MAX_SHORT_LENGTH),
            summary=clean_text(data.get("summary"), self.MAX_SUMMARY_LENGTH),
            skills=self._skills(data.get("skills")),
            tech_stack=clean_list(data.get("tech_stack"), self.MAX_TECH, self.MAX_SHORT_LENGTH),
            red_flags=clean_list(data.get("red_flags"), self.MAX_RED_FLAGS, self.MAX_ITEM_LENGTH),
            questions=questions,
        )

    def _skills(self, value: Any) -> List[Skill]:
        skills: List[Skill] = []
        for raw in value if isinstance(value, list) else []:
            if not isinstance(raw, dict):
                continue
            name = clean_text(raw.get("name"), self.MAX_SHORT_LENGTH)
            if name and name.lower() not in (s.name.lower() for s in skills):
                skills.append(Skill(name=name, level=clean_text(raw.get("level"), self.MAX_SHORT_LENGTH) or ""))
            if len(skills) == self.MAX_SKILLS:
                break
        return skills
