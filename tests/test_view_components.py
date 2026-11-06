"""Pure helpers of the view components (no Streamlit runtime needed)."""

import math

import pytest

from interview.i18n import translate
from interview.models import Evaluation, Language, Mistake, QuestionText
from interview.views.components.evaluation_box import render_evaluation_box, score_hue
from interview.views.components.language_switcher import FLAG_SVGS
from interview.views.components.score_card import (
    DEFAULT_MAX_SCORE as MAX_SCORE,
)
from interview.views.components.score_card import (
    SCORE_BANDS,
    UNAVAILABLE_BAND,
    arc_offset,
    classify,
    normalize_score,
    render_score_card,
)
from interview.views.components.styles import loading_overlay


@pytest.mark.parametrize(
    "raw, expected",
    [
        (None, None),
        (True, None),
        ("abc", None),
        (float("nan"), None),
        ([1], None),
        (0, 0),
        (55, 55),
        ("72", 72),
        (49.5, 50),
        (120, 100),
        (-5, 0),
    ],
)
def test_normalize_score(raw, expected):
    assert normalize_score(raw) == expected


@pytest.mark.parametrize(
    "score, label",
    [
        (100, "score.band.excellent"),
        (90, "score.band.excellent"),
        (89, "score.band.strong"),
        (75, "score.band.strong"),
        (60, "score.band.good"),
        (40, "score.band.moderate"),
        (20, "score.band.weak"),
        (19, "score.band.failed"),
        (0, "score.band.failed"),
        (None, "score.band.unavailable"),
    ],
)
def test_classify(score, label):
    assert classify(score).label == label


@pytest.mark.parametrize(
    "score, max_score, label",
    [
        (108, 120, "score.band.excellent"),
        (107, 120, "score.band.strong"),
        (90, 120, "score.band.strong"),
        (72, 120, "score.band.good"),
        (71, 120, "score.band.moderate"),
        (23, 120, "score.band.failed"),
        (9, 10, "score.band.excellent"),
        (5, 0, "score.band.unavailable"),
    ],
)
def test_classify_scales_with_maximum(score, max_score, label):
    assert classify(score, max_score).label == label


def test_bands_are_sorted_and_cover_zero():
    mins = [band.min_percent for band in SCORE_BANDS]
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


def test_score_card_with_real_maximum():
    html = render_score_card(87, 120)
    assert 'aria-valuenow="87"' in html and 'aria-valuemax="120"' in html
    assert "Score: 87/120" in html and "/ 120" in html
    assert "Moderate" not in html and "Good" in html  # 72.5 % of 120
    assert arc_offset(60, 120) == pytest.approx(arc_offset(50))
    assert normalize_score(130, 120) == 120


def test_score_card_custom_aria_label():
    assert 'aria-label="CV match"' in render_score_card(70, aria_label="CV match")
    assert 'aria-label="Overall score"' in render_score_card(70)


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


# ---------- evaluation box ----------


def _t(key, **params):
    return translate("en", key, **params)


def test_score_hue_runs_red_yellow_green():
    assert score_hue(0) == 0 and score_hue(5) == 60 and score_hue(10) == 120
    assert score_hue(None) is None


def test_evaluation_box_shows_score_mistakes_and_expected_answer_escaped():
    ev = Evaluation(
        QuestionText("Q"),
        3,
        "<b>Too short</b>",
        mistakes=[Mistake("x < y", "y > x")],
        expected_answer="Mention <script>",
    )
    html = render_evaluation_box(ev, _t)
    assert "3/10" in html and "hsl(36,85%,94%)" in html
    assert "&lt;b&gt;Too short" in html and "<b>Too" not in html
    assert "Wrong:" in html and "x &lt; y" in html and "Correct:" in html
    assert "What a proper answer would contain" in html and "&lt;script&gt;" in html


def test_evaluation_box_minimal_and_unevaluated():
    good = render_evaluation_box(Evaluation(QuestionText("Q"), 10, "Great"), _t)
    assert "10/10" in good and "Mistakes" not in good and "proper answer" not in good
    failed = render_evaluation_box(Evaluation(QuestionText("Q"), None, "Could not"), _t)
    assert "–/10" in failed and "#f3f4f6" in failed


def test_escape_markdown_can_keep_inline_code():
    from interview.views.components import escape_markdown

    assert escape_markdown("a_b `x_y`") == "a\\_b \\`x\\_y\\`"
    assert (
        escape_markdown("**a_b** uses `__len__` and `x*y`", keep_code=True)
        == "\\*\\*a\\_b\\*\\* uses `__len__` and `x*y`"
    )
    assert escape_markdown("unclosed `tick_", keep_code=True) == "unclosed \\`tick\\_"
