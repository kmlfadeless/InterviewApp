"""The interview results as a PDF document ("Save results as PDF" on the results page).

Built locally with `fpdf2` (no LLM call). Texts come in the app language through `translate`; the bundled DejaVu
fonts (`interview/assets/fonts`, free licence) cover Latin and Cyrillic. Every text — LLM output and the
candidate's answers — is written as plain text, never interpreted as markup.
"""

import colorsys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

from fpdf import FPDF
from fpdf.enums import WrapMode, XPos, YPos

from interview.models import Advice, Evaluation, InterviewResult, InterviewSummary

Translate = Callable[..., str]  # (key, **params) -> text

FONT_DIR = Path(__file__).resolve().parent.parent / "assets" / "fonts"
SANS, MONO = "DejaVu", "DejaVuMono"

TEXT = (17, 24, 39)
MUTED = (107, 114, 128)
WRONG = (153, 27, 27)
CORRECT = (22, 101, 52)
CODE_BG = (243, 244, 246)
RULE = (209, 213, 219)
UNEVALUATED = (156, 163, 175)

LINE = 5.2  # mm per line of body text


def _score_color(score: int | None) -> tuple[int, int, int]:
    """Red (0) through yellow (5) to green (10), like the boxes on the results page; grey when not evaluated."""
    if score is None:
        return UNEVALUATED
    share = min(max(score, 0), Evaluation.MAX_SCORE) / Evaluation.MAX_SCORE
    r, g, b = colorsys.hls_to_rgb(share / 3, 0.38, 0.7)  # hue 0..120°
    return round(r * 255), round(g * 255), round(b * 255)


class _ResultPdf(FPDF):
    def __init__(self, footer_text: str):
        super().__init__(format="A4")
        self.footer_text = footer_text
        self.set_margins(18, 16, 18)
        self.set_auto_page_break(True, margin=16)
        self.add_font(SANS, "", str(FONT_DIR / "DejaVuSans.ttf"))
        self.add_font(SANS, "B", str(FONT_DIR / "DejaVuSans-Bold.ttf"))
        self.add_font(MONO, "", str(FONT_DIR / "DejaVuSansMono.ttf"))

    def footer(self) -> None:
        self.set_y(-11)
        self.set_font(SANS, "", 8)
        self.set_text_color(*MUTED)
        self.cell(0, 4, f"{self.footer_text} · {self.page_no()}/{{nb}}", align="C")

    # ---------- building blocks ----------

    def para(self, value: Any, size: float = 10.5, bold: bool = False, color=TEXT, after: float = 1.5) -> None:
        self.set_font(SANS, "B" if bold else "", size)
        self.set_text_color(*color)
        self.multi_cell(0, LINE * size / 10.5, str(value), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(after)

    def heading(self, value: str, size: float = 14) -> None:
        self.ln(2)
        self.para(value, size=size, bold=True, after=2)

    def bullets(self, items: list[str]) -> None:
        self.set_text_color(*TEXT)
        for item in items:
            self.set_font(SANS, "", 10.5)
            self.cell(5, LINE, "•")
            self.multi_cell(0, LINE, item, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.ln(1)
        self.ln(0.5)

    def advice(self, items: list[Advice]) -> None:
        for item in items:
            self.set_font(SANS, "B", 10.5)
            self.set_text_color(*TEXT)
            self.cell(5, LINE, "•")
            self.multi_cell(0, LINE, item.title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.set_x(self.l_margin + 5)
            self.set_font(SANS, "", 10.5)
            self.multi_cell(0, LINE, item.advice, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
            self.ln(1.5)

    def code(self, value: str) -> None:
        self.set_font(MONO, "", 8.5)
        self.set_text_color(*TEXT)
        self.set_fill_color(*CODE_BG)
        self.multi_cell(
            0, 4.2, value.expandtabs(4), fill=True, wrapmode=WrapMode.CHAR, padding=2,
            new_x=XPos.LMARGIN, new_y=YPos.NEXT,
        )  # fmt: skip
        self.ln(2)

    def rule(self) -> None:
        self.ln(1)
        self.set_draw_color(*RULE)
        self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
        self.ln(4)


def _evaluation(pdf: _ResultPdf, number: int, ev: Evaluation, t: Translate) -> None:
    question = ev.question
    pdf.para(f"{number}. {question.text}", size=11.5, bold=True, after=2)
    if question.snippet:
        pdf.code(question.snippet.code)
    pdf.para(t("results.your_answer"), size=9, color=MUTED, after=0.5)
    pdf.para(question.answer_as_text() or "—", after=2.5)

    max_score = Evaluation.MAX_SCORE
    score = (
        t("evaluation.score", score=ev.score, max=max_score)
        if ev.is_evaluated
        else t("evaluation.score_unavailable", max=max_score)
    )
    pdf.para(f"{t('evaluation.explanation')}: {score}", bold=True, color=_score_color(ev.score), after=0.5)
    pdf.para(ev.comment, after=2)
    if ev.mistakes:
        pdf.para(t("evaluation.mistakes"), bold=True, after=1)
        for mistake in ev.mistakes:
            pdf.para(f"{t('evaluation.wrong')} {mistake.wrong}", color=WRONG, after=0.5)
            pdf.para(f"{t('evaluation.correct')} {mistake.correct}", color=CORRECT, after=1.5)
    if ev.expected_answer:
        pdf.para(t("evaluation.expected"), bold=True, after=1)
        pdf.para(ev.expected_answer, after=2)
    pdf.rule()


def _summary(pdf: _ResultPdf, summary: InterviewSummary, t: Translate) -> None:
    pdf.heading(t("results.summary_title"), size=15)
    pdf.para(summary.overview, after=2)
    if summary.strengths:
        pdf.heading(t("results.strengths"), size=12.5)
        pdf.bullets(summary.strengths)
    if summary.problems:
        pdf.heading(t("results.problems"), size=12.5)
        pdf.advice(summary.problems)
    if summary.fit or summary.fit_improvements:
        pdf.heading(t("results.fit"), size=12.5)
        if summary.fit:
            pdf.para(summary.fit, after=2)
        if summary.fit_improvements:
            pdf.para(t("results.fit_improvements"), bold=True, after=1)
            pdf.bullets(summary.fit_improvements)
    if summary.other_positions:
        pdf.heading(t("results.other_positions"), size=12.5)
        pdf.advice(summary.other_positions)


def build_result_pdf(
    result: InterviewResult,
    summary: InterviewSummary | None,
    position_title: str,
    translate: Translate,
    today: date | None = None,
) -> bytes:
    """The results page as a PDF: overall score, the summary (when there is one), then every question with the
    answer and its evaluation."""
    t = translate
    pdf = _ResultPdf(footer_text=t("results.title"))
    pdf.set_title(t("results.title"))
    pdf.add_page()

    pdf.para(t("results.title"), size=20, bold=True, after=1)
    pdf.para(t("question.position", title=position_title), size=11, color=MUTED, after=0.5)
    pdf.para((today or date.today()).isoformat(), size=9, color=MUTED, after=4)

    overall = f"{result.total}/{result.max_total} ({result.percent}%)" if result.max_total else "–"
    pdf.para(f"{t('results.overall')}: {overall}", size=13, bold=True, after=1)
    skipped = len(result.evaluations) - len(result.evaluated)
    if skipped:
        pdf.para(t("results.not_evaluated", count=skipped), size=9, color=MUTED, after=1)

    if summary:
        _summary(pdf, summary, t)
    pdf.ln(2)
    pdf.rule()
    for i, ev in enumerate(result.evaluations):
        _evaluation(pdf, i + 1, ev, t)
    return bytes(pdf.output())
