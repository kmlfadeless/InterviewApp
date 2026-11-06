from dataclasses import dataclass
from typing import Optional

from interview.models.language import Language


@dataclass(frozen=True)
class CvMatch:
    """How well the candidate's CV matches the position, 0..MAX_SCORE.

    `approximate` is True when the position is only a hand-typed job title (no posting details), so the
    requirements were inferred from the title. `summary` (in `language`) briefly says why.
    """

    MAX_SCORE = 100  # class constant (not a dataclass field)

    score: int
    approximate: bool
    language: Language
    summary: Optional[str] = None
