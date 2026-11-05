"""Pure helpers of the view components (no Streamlit runtime needed)."""

import math

import pytest

from interview.models import Language
from interview.views.components.language_switcher import FLAG_SVGS
from interview.views.components.score_card import (
    MAX_SCORE, SCORE_BANDS, UNAVAILABLE_BAND, arc_offset, classify, normalize_score, render_score_card,
)
from interview.views.components.styles import loading_overlay


@pytest.mark.parametrize("raw, expected", [
    (None, None), (True, None), ("abc", None), (float("nan"), None), ([1], None),
    (0, 0), (55, 55), ("72", 72), (49.5, 50), (120, 100), (-5, 0),
])
def test_normalize_score(raw, expected):
    assert normalize_score(raw) == expected


@pytest.mark.parametrize("score, label", [
    (100, "score.band.excellent"), (90, "score.band.excellent"), (89, "score.band.strong"),
    (75, "score.band.strong"), (60, "score.band.good"), (40, "score.band.moderate"),
    (20, "score.band.weak"), (19, "score.band.failed"), (0, "score.band.failed"),
    (None, "score.band.unavailable"),
])
def test_classify(score, label):
    assert classify(score).label == label


def test_bands_are_sorted_and_cover_zero():
    mins = [band.min_score for band in SCORE_BANDS]
    assert mins == sorted(mins, reverse=True) and mins[-1] == 0


def test_arc_offset_bounds():
    assert arc_offset(MAX_SCORE) == pytest.approx(0)
    full = arc_offset(0)
    assert arc_offset(50) == pytest.approx(full / 2)
    assert full > 0 and not math.isnan(full)


def test_score_card_conveys_score_in_text_and_aria():
    html = render_score_card(80)
    assert 'aria-valuenow="80"' in html
    assert "Score: 80/100" in html
    assert "Strong" in html and "Match" in html
    assert 'class="sc-arc"' in html


def test_score_card_unavailable_and_zero_have_no_arc():
    unavailable = render_score_card(None)
    assert "aria-valuenow" not in unavailable
    assert UNAVAILABLE_BAND.color in unavailable
    assert 'class="sc-arc"' not in unavailable
    assert 'class="sc-arc"' not in render_score_card(0)


def test_score_card_uses_given_translate_and_escapes():
    html = render_score_card(95, translate=lambda key, **params: "<b>" + key)
    assert "<b>score" not in html
    assert "&lt;b&gt;score.text" in html


def test_loading_overlay_escapes_text():
    html = loading_overlay("<Title>", "a & b")
    assert "&lt;Title&gt;" in html and "a &amp; b" in html
    assert 'role="status"' in html


def test_every_language_has_a_flag():
    assert set(FLAG_SVGS) == set(Language)


def test_russian_flag_is_white_blue_white():
    svg = FLAG_SVGS[Language.RUSSIAN].lower()
    assert "#fff" in svg and "#1f5ccc" in svg
    assert "#d52b1e" not in svg and "red" not in svg  # not the state flag
