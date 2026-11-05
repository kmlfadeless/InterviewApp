from dataclasses import dataclass, field
from typing import List


@dataclass
class Position:
    """The position the candidate applies for."""

    name: str = ""
    requirements: List[str] = field(default_factory=list)  # reserved for later

    @property
    def is_general(self) -> bool:
        """True when no position was given — questions will be general."""
        return not self.name.strip()

    @property
    def title(self) -> str:
        return self.name.strip() or "General interview"

    def describe(self) -> str:
        """Text describing the position for the LLM prompt."""
        if self.is_general:
            return "No specific position was given. Ask general interview questions."
        text = f"The candidate applies for the position: {self.name.strip()}."
        if self.requirements:
            text += "\nRequirements:\n" + "\n".join(f"- {r}" for r in self.requirements)
        return text
