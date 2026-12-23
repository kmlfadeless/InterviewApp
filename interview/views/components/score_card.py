"""Reusable radial score-card component.

- `score_card(score, max_score)` renders the card in Streamlit.
- `render_score_card(score, max_score)` returns the standalone HTML document (useful for previews/tests).

`max_score` is the most points the candidate could get (10 per evaluated question), so it changes
with the number of questions; the bands are defined as shares of it and scale along.

The card is rendered through `st.components.v1.html` (a sandboxed iframe) on purpose:
`st.html` sanitises its input with DOMPurify's HTML-only profile, which strips every `<svg>`
element, so the progress ring would silently disappear.

Every threshold, label, colour and icon comes from `SCORE_BANDS`; change them only there.
Labels are locale keys (`locales/*.json`); pass `translate` to render them in the app language.
"""

import html
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import streamlit.components.v1 as components

from interview.i18n import translate as _translate

Translate = Callable[..., str]  # (key, **params) -> text


def _english(key: str, **params: Any) -> str:
    return _translate("en", key, **params)


DEFAULT_MAX_SCORE = 100


@dataclass(frozen=True)
class ScoreBand:
    min_percent: int  # inclusive lower bound, in percent of the maximum score
    label: str  # locale key
    color: str  # progress arc, centre number and icon background
    icon: str  # glyph in the status badge (decorative — the text label carries the meaning)


# Highest band first; the first band whose `min_percent` (share of the maximum) the score reaches wins.
SCORE_BANDS: tuple[ScoreBand, ...] = (
    ScoreBand(90, "score.band.excellent", "#15803d", "&#9733;"),  # dark green, star
    ScoreBand(75, "score.band.strong", "#16a34a", "&#10003;"),  # green, check
    ScoreBand(60, "score.band.good", "#84cc16", "&#10003;"),  # light green, check
    ScoreBand(40, "score.band.moderate", "#eab308", "!"),  # yellow, warning
    ScoreBand(20, "score.band.weak", "#f97316", "&#8595;"),  # orange, down arrow
    ScoreBand(0, "score.band.failed", "#dc2626", "&#10005;"),  # red, cross
)

# Used when the score is missing or not a number.
UNAVAILABLE_BAND = ScoreBand(0, "score.band.unavailable", "#9ca3af", "?")

TRACK_COLOR = "#e5e7eb"  # very light grey full-circle track

# Ring geometry (SVG user units; the SVG is drawn at DIAMETER px on desktop).
DIAMETER = 220
STROKE = 18
_CENTER = DIAMETER / 2
_RADIUS = (DIAMETER - STROKE) / 2  # keeps the stroke fully inside the viewBox
_CIRCUMFERENCE = 2 * math.pi * _RADIUS

COMPONENT_HEIGHT = 370  # iframe height in px; fits the card incl. one wrapped label line


def normalize_score(score: Any, max_score: int = DEFAULT_MAX_SCORE) -> int | None:
    """Coerce any input to an int in 0..max_score, or None if it is missing / not a number.

    Out-of-range numbers are clamped (e.g. 120 -> 100, -5 -> 0).
    """
    if score is None or isinstance(score, bool):
        return None
    try:
        value = float(score)
    except TypeError, ValueError:
        return None
    if math.isnan(value):
        return None
    return int(round(min(max(value, 0), max_score)))


def classify(score: Any, max_score: int = DEFAULT_MAX_SCORE) -> ScoreBand:
    value = normalize_score(score, max_score)
    if value is None or max_score <= 0:
        return UNAVAILABLE_BAND
    return next(band for band in SCORE_BANDS if 100 * value >= band.min_percent * max_score)


def arc_offset(value: int, max_score: int = DEFAULT_MAX_SCORE) -> float:
    """stroke-dashoffset that leaves exactly value/max_score of the circumference coloured."""
    return _CIRCUMFERENCE * (1 - value / max_score)


_CSS = f"""
html, body {{ margin: 0; padding: 0; background: transparent; }}
@keyframes sc-fill {{ from {{ stroke-dashoffset: {_CIRCUMFERENCE:.2f}; }} }}
@keyframes sc-pop {{ from {{ opacity: 0; transform: scale(.96); }} }}
.sc-card {{
    box-sizing: border-box; width: calc(100% - 24px); max-width: 320px; margin: 8px auto 20px;
    padding: 28px 20px 22px; background: #ffffff; color: #111827;
    border: 1px solid #e5e7eb; border-radius: 18px; box-shadow: 0 6px 20px rgba(17,24,39,.08);
    font-family: "Source Sans Pro", "Source Sans 3", system-ui, -apple-system, sans-serif;
    text-align: center; animation: sc-pop .45s ease-out;
}}
.sc-gauge {{ width: 100%; max-width: {DIAMETER}px; margin: 0 auto; }}
.sc-gauge svg {{ display: block; width: 100%; height: auto; overflow: visible; }}
.sc-arc {{ animation: sc-fill 1.4s cubic-bezier(.25,.8,.25,1); }}
.sc-max {{ font-size: 20px; font-weight: 600; }}
.sc-label {{ margin-top: 16px; font-size: 17px; line-height: 1.5; }}
.sc-nowrap {{ white-space: nowrap; }}
.sc-icon {{
    display: inline-flex; align-items: center; justify-content: center; vertical-align: -4px;
    margin-left: 6px; width: 22px; height: 22px; border-radius: 50%;
    color: #ffffff; font-size: 13px; font-weight: 700;
}}
@media (prefers-reduced-motion: reduce) {{ .sc-card, .sc-arc {{ animation: none; }} }}
"""


def render_score_card(
    score: Any, max_score: int = DEFAULT_MAX_SCORE, translate: Translate = _english, aria_label: str | None = None
) -> str:
    """Standalone HTML document for the card. `score` is 0..max_score; None/invalid (or max_score <= 0)
    shows 'unavailable'. `aria_label` names the meter for screen readers (default: "Overall score")."""
    t = translate
    max_score = max(int(max_score), 0)
    value = normalize_score(score, max_score) if max_score else None
    band = classify(value, max_score)
    label = t(band.label)
    center_text = "&ndash;" if value is None else str(value)
    score_text = html.escape(
        t("score.text_unavailable", max=max_score) if value is None else t("score.text", value=value, max=max_score)
    )
    aria_value = label if value is None else t("score.aria_value", value=value, max=max_score, band=label)

    # Keep the last word of the label glued to the icon so they wrap together.
    head, _, tail = label.rpartition(" ")
    label_head = html.escape(head + " ") if head else ""
    label_tail = html.escape(tail)

    c, r = f"{_CENTER:g}", f"{_RADIUS:g}"
    # Foreground arc: starts at 12 o'clock (rotate -90°) and runs clockwise.
    # Omitted for 0/None so a round line-cap doesn't leave a coloured dot on an empty ring.
    arc = ""
    if value:
        arc = (
            f'<circle class="sc-arc" cx="{c}" cy="{c}" r="{r}" fill="none" '
            f'stroke="{band.color}" stroke-width="{STROKE}" stroke-linecap="round" '
            f'stroke-dasharray="{_CIRCUMFERENCE:.2f}" stroke-dashoffset="{arc_offset(value, max_score):.2f}" '
            f'transform="rotate(-90 {c} {c})"/>'
        )

    meter_attrs = (
        f'role="meter" aria-label="{html.escape(aria_label or t("score.aria_label"))}" aria-valuetext="{html.escape(aria_value)}" '
        f'aria-valuemin="0" aria-valuemax="{max_score}"'
    )
    if value is not None:
        meter_attrs += f' aria-valuenow="{value}"'

    number_size = 76 if len(center_text) <= 2 else 62 if len(center_text) == 3 else 50  # more digits, less room
    # The maximum under the number ("/ 120"), so the points read correctly without the label below.
    max_text = (
        ""
        if value is None
        else (
            f'<text class="sc-max" x="{c}" y="{_CENTER + 52:g}" text-anchor="middle" fill="#6b7280" '
            f'font-family="Source Sans Pro, Source Sans 3, system-ui, -apple-system, sans-serif">/ {max_score}</text>'
        )
    )

    return f"""<!doctype html>
<html><head><meta charset="utf-8"><style>{_CSS}</style></head>
<body>
<div class="sc-card">
  <div class="sc-gauge" {meter_attrs}>
    <svg viewBox="0 0 {DIAMETER} {DIAMETER}" width="{DIAMETER}" height="{DIAMETER}"
         aria-hidden="true" focusable="false">
      <circle class="sc-track" cx="{c}" cy="{c}" r="{r}" fill="none"
              stroke="{TRACK_COLOR}" stroke-width="{STROKE}"/>
      {arc}
      <text x="{c}" y="{_CENTER - 6:g}" text-anchor="middle" dominant-baseline="central"
            font-size="{number_size}" font-weight="800" fill="{band.color}"
            font-family="Source Sans Pro, Source Sans 3, system-ui, -apple-system, sans-serif">{center_text}</text>
      {max_text}
    </svg>
  </div>
  <div class="sc-label">
    {score_text} &mdash; <strong>{label_head}<span class="sc-nowrap">{label_tail}<span class="sc-icon"
      style="background:{band.color}" aria-hidden="true">{band.icon}</span></span></strong>
  </div>
</div>
</body></html>
"""


def score_card(
    score: Any,
    max_score: int = DEFAULT_MAX_SCORE,
    height: int = COMPONENT_HEIGHT,
    translate: Translate = _english,
    aria_label: str | None = None,
) -> None:
    """Render the score card in the current Streamlit container."""
    components.html(render_score_card(score, max_score, translate, aria_label), height=height)
