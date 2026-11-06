from dataclasses import dataclass, field
from typing import Optional

from interview.models.language import Language


@dataclass(frozen=True)
class Advice:
    """A named point with practical advice: a recurring problem and how to fix it, or a position and why it fits."""

    title: str
    advice: str


@dataclass
class InterviewSummary:
    """Overall feedback on a finished interview (all texts in `language`), written by the LLM from all evaluations.

    `fit` and `fit_improvements` compare the CV with the position and are only filled when a CV was analysed;
    `other_positions` are suggested only when the candidate's background clearly points elsewhere.
    """

    language: Language
    overview: str  # a few sentences on how the interview went overall
    strengths: list[str] = field(default_factory=list)
    problems: list[Advice] = field(default_factory=list)  # recurring problems in the answers + how to close each gap
    fit: Optional[str] = None  # the experience from the CV compared with what the position needs
    fit_improvements: list[str] = field(default_factory=list)  # what would make the candidate a better fit
    other_positions: list[Advice] = field(default_factory=list)  # positions that suit the background better
