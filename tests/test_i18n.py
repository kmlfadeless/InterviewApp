import json
import re
import string
from pathlib import Path

import pytest

from interview.errors import PageUnavailableError
from interview.i18n import LOCALES_DIR, Message, translate
from interview.models import Language

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _load(code: str) -> dict:
    return json.loads((LOCALES_DIR / f"{code}.json").read_text(encoding="utf-8"))


def _placeholders(template: str) -> set:
    return {name for _, name, _, _ in string.Formatter().parse(template) if name}


# ---------- translate() ----------


def test_translate_with_language_and_code():
    assert translate(Language.GERMAN, "question.next") == _load("de")["question.next"]
    assert translate("de", "question.next") == _load("de")["question.next"]


def test_translate_fills_placeholders():
    assert translate("en", "question.progress", number=2, total=10) == "Question 2 of 10"


def test_translate_message_merges_params():
    msg = Message("question.progress", {"number": 1, "total": 5})
    assert translate("en", msg) == "Question 1 of 5"
    assert translate("en", msg, total=7) == "Question 1 of 7"


def test_translate_keeps_missing_placeholders():
    assert translate("en", "question.progress", number=3) == "Question 3 of {total}"


def test_translate_falls_back_to_english_then_key():
    assert translate("xx", "question.next") == "Next"
    assert translate(None, "question.next") == "Next"
    assert translate("en", "no.such.key") == "no.such.key"


def test_error_carries_translatable_message():
    err = PageUnavailableError("error.import_unavailable", detail="http_403")
    assert err.message == Message("error.import_unavailable", {"detail": "http_403"})
    assert translate("en", err.message) == (
        "Unable to import this job posting automatically. Please copy and paste the job description manually."
    )  # the detail is never shown


# ---------- locale files ----------


@pytest.mark.parametrize("lang", list(Language))
def test_every_language_has_a_locale_file(lang):
    assert (LOCALES_DIR / f"{lang.code}.json").exists()


@pytest.mark.parametrize("lang", [lang for lang in Language if lang is not Language.ENGLISH])
def test_locales_have_same_keys_and_placeholders_as_english(lang):
    en, other = _load("en"), _load(lang.code)
    assert set(other) == set(en), "keys differ from en.json"
    for key, template in en.items():
        assert _placeholders(other[key]) == _placeholders(template), f"placeholders differ for {key!r}"
        assert other[key].strip(), f"empty translation for {key!r}"


def test_every_locale_key_used_in_code_exists():
    """String literals that look like locale keys in the code must be present in en.json."""
    en = _load("en")
    prefixes = {key.split(".")[0] for key in en}
    pattern = re.compile(r"""["']((?:{})\.[a-z_.]+)["']""".format("|".join(sorted(prefixes))))
    used = set()
    for path in (PROJECT_ROOT / "interview").rglob("*.py"):
        used |= set(pattern.findall(path.read_text(encoding="utf-8")))
    assert used, "pattern found no keys — check the test"
    missing = sorted(k for k in used if k not in en)
    assert not missing, f"keys used in code but missing from en.json: {missing}"
