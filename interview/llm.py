"""OpenRouter client for generating interview questions."""

import json
import os
import re
from typing import List

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
QUESTION_MODEL = "openai/gpt-6-luna"
NUM_QUESTIONS = 10

_PROMPT = (
    f"Generate {NUM_QUESTIONS} varied job interview questions. Mix behavioural, "
    "soft-skill, hard-skill and situational questions. Pick them randomly so each "
    "interview feels different. Respond ONLY with a JSON array of "
    f"{NUM_QUESTIONS} strings, no numbering, no extra text."
)


def _client() -> OpenAI:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY is not set (expected in .env).")
    return OpenAI(base_url=OPENROUTER_BASE_URL, api_key=api_key)


def _parse_questions(text: str) -> List[str]:
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if match:
        try:
            items = json.loads(match.group(0))
            return [str(q).strip() for q in items if str(q).strip()]
        except json.JSONDecodeError:
            pass
    # Fallback: one question per line, strip any leading numbering/bullets.
    lines = (re.sub(r"^\s*(\d+[.)]|[-*])\s*", "", ln).strip() for ln in text.splitlines())
    return [ln for ln in lines if ln]


def generate_questions() -> List[str]:
    """Return NUM_QUESTIONS random interview questions from the LLM."""
    response = _client().chat.completions.create(
        model=QUESTION_MODEL,
        messages=[{"role": "user", "content": _PROMPT}],
        temperature=1.0,
    )
    questions = _parse_questions(response.choices[0].message.content or "")
    if len(questions) < NUM_QUESTIONS:
        raise RuntimeError(f"Model returned {len(questions)} questions, expected {NUM_QUESTIONS}.")
    return questions[:NUM_QUESTIONS]
