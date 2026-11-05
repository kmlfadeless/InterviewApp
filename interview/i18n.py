"""UI translations. Shared by all layers (like `errors.py`); imports nothing from the app.

Strings live in `locales/<code>.json` (flat keys, `{name}` placeholders). Code that produces a
user-facing message without knowing the language (errors, validation) returns a `Message`;
the view translates it with the current app language, so it follows a later language switch.
"""

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Mapping, Union

LOCALES_DIR = Path(__file__).resolve().parents[1] / "locales"
FALLBACK_CODE = "en"


@dataclass(frozen=True)
class Message:
    """A translatable message: a key from the locale files plus its placeholder values."""

    key: str
    params: Mapping[str, Any] = field(default_factory=dict)


class _KeepMissing(dict):
    def __missing__(self, name: str) -> str:
        return "{" + name + "}"


@lru_cache(maxsize=None)
def _strings(code: str) -> Dict[str, str]:
    path = LOCALES_DIR / f"{code}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def translate(language: Any, key: Union[str, Message], **params: Any) -> str:
    """`language` is a `Language` (anything with `.code`) or a code like "de".
    Falls back to English, then to the key itself, so a missing string never crashes the UI."""
    if isinstance(key, Message):
        params = {**key.params, **params}
        key = key.key
    code = getattr(language, "code", language) or FALLBACK_CODE
    template = _strings(code).get(key) or _strings(FALLBACK_CODE).get(key) or key
    return template.format_map(_KeepMissing(params)) if params else template
