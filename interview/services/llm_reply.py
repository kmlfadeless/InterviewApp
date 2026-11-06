"""Helpers for JSON replies of the LLM about third-party content (job postings, CVs).

The content is untrusted and the model may answer sloppily, so everything is type-checked and capped.
"""

import json
import re
from typing import Any, Optional


def parse_json_object(reply: str) -> dict[str, Any]:
    """The first `{...}` block of the reply as a dict; {} when there is none or it isn't valid JSON."""
    match = re.search(r"\{.*\}", reply, re.DOTALL)
    try:
        data = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        data = {}
    return data if isinstance(data, dict) else {}


def clean_text(value: Any, max_length: int) -> Optional[str]:
    """Single-line string or None; over-long values are dropped (likely garbage), not cut."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    return text if 0 < len(text) <= max_length else None


def clean_list(value: Any, max_items: int, max_length: int) -> list[str]:
    """Up to `max_items` unique (case-insensitive), non-empty strings."""
    if not isinstance(value, list):
        return []
    items: list[str] = []
    for raw in value:
        text = clean_text(raw, max_length)
        if text and text.lower() not in (i.lower() for i in items):
            items.append(text)
        if len(items) == max_items:
            break
    return items


def parse_score(value: Any, max_score: int) -> Optional[int]:
    """Round and clamp a numeric score; reject booleans and non-finite values."""
    if isinstance(value, bool):
        return None
    try:
        score = round(float(value))
    except (TypeError, ValueError, OverflowError):
        return None
    return min(max(score, 0), max_score)
