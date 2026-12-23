"""Coloured box with the evaluation of one answer: score, explanation, mistakes and the expected answer.

The colour runs continuously from red (0 points) through yellow (5) to green (10). It is only a
visual aid: the score is always written out as text too. Rendered through `st.html` (no SVG needed);
every LLM-produced text is HTML-escaped.
"""

import html
from collections.abc import Callable
from typing import Any

from interview.models import Evaluation

Translate = Callable[..., str]  # (key, **params) -> text

UNEVALUATED_HUE: float | None = None  # grey box for answers that could not be evaluated

CSS = """
<style>
.ev-box { margin: 4px 0 2px; padding: 12px 16px; border-radius: 10px; border-left: 6px solid; color: #111827;
          font-size: 0.95rem; line-height: 1.5; }
.ev-head { display: flex; align-items: center; gap: 10px; margin-bottom: 6px; }
.ev-score { display: inline-block; padding: 2px 10px; border-radius: 999px; font-weight: 700; background: #ffffff;
            border: 2px solid; white-space: nowrap; }
.ev-title { font-weight: 700; }
.ev-text { white-space: pre-line; margin: 0; }
.ev-section { margin-top: 10px; font-weight: 700; }
.ev-box ul { margin: 4px 0 0; padding-left: 1.2rem; }
.ev-box li { margin-bottom: 6px; }
.ev-wrong { color: #991b1b; }
.ev-correct { color: #166534; }
</style>
"""


def score_hue(score: int | None) -> float | None:
    """HSL hue for a 0..MAX_SCORE score: 0 = red, 60 = yellow, 120 = green; None when not evaluated."""
    if score is None:
        return UNEVALUATED_HUE
    share = min(max(score, 0), Evaluation.MAX_SCORE) / Evaluation.MAX_SCORE
    return round(120 * share, 1)


def _colors(hue: float | None) -> str:
    if hue is None:
        return "background:#f3f4f6;border-color:#9ca3af;"
    return f"background:hsl({hue:g},85%,94%);border-color:hsl({hue:g},70%,40%);"


def _text(value: Any) -> str:
    return html.escape(str(value))


def render_evaluation_box(evaluation: Evaluation, translate: Translate) -> str:
    t = translate
    max_score = Evaluation.MAX_SCORE
    hue = score_hue(evaluation.score)
    if evaluation.is_evaluated:
        score_text = t("evaluation.score", score=evaluation.score, max=max_score)
    else:
        score_text = t("evaluation.score_unavailable", max=max_score)
    border = "#9ca3af" if hue is None else f"hsl({hue:g},70%,40%)"

    parts = [
        f'<div class="ev-box" style="{_colors(hue)}" role="group" aria-label="{_text(score_text)}">',
        '<div class="ev-head">',
        f'<span class="ev-score" style="border-color:{border}">{_text(score_text)}</span>',
        f'<span class="ev-title">{_text(t("evaluation.explanation"))}</span>',
        "</div>",
        f'<p class="ev-text">{_text(evaluation.comment)}</p>',
    ]
    if evaluation.mistakes:
        parts.append(f'<div class="ev-section">{_text(t("evaluation.mistakes"))}</div><ul>')
        for mistake in evaluation.mistakes:
            parts.append(
                f'<li><span class="ev-wrong"><strong>{_text(t("evaluation.wrong"))}</strong> {_text(mistake.wrong)}'
                f'</span><br><span class="ev-correct"><strong>{_text(t("evaluation.correct"))}</strong> '
                f"{_text(mistake.correct)}</span></li>"
            )
        parts.append("</ul>")
    if evaluation.expected_answer:
        parts.append(
            f'<div class="ev-section">{_text(t("evaluation.expected"))}</div>'
            f'<p class="ev-text">{_text(evaluation.expected_answer)}</p>'
        )
    parts.append("</div>")
    return "".join(parts)
