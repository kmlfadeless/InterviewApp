import streamlit as st

from interview.controllers import InterviewController
from interview.models import Advice
from interview.views.components import escape_markdown, loading_overlay, render_evaluation_box, score_card
from interview.views.components.evaluation_box import CSS as EVALUATION_CSS
from interview.views.components.usage_panel import usage_panel
from interview.views.question_view import position_title, show_code


def _md(text: str) -> str:
    """LLM text as Markdown: escaped, inline code kept as code."""
    return escape_markdown(text, keep_code=True)


def _advice_list(items: list[Advice]) -> None:
    st.markdown("\n".join(f"- **{_md(item.title)}**  \n{_md(item.advice)}" for item in items))


def _summary(controller: InterviewController) -> None:
    """Overall feedback: strengths, recurring problems with advice, the CV compared with the position (with a CV)
    and other positions that may suit the candidate. Written after the scores, behind its own overlay (see render)."""
    state, t = controller.state, controller.t
    summary = state.summary
    if not (summary or state.summary_error):
        return
    with st.container(key="summary", border=True):
        st.header(t("results.summary_title"), anchor=False)
        if state.summary_error:
            st.warning(t(state.summary_error), icon=":material/warning:")
            st.button(t("results.summary_retry"), key="summary_retry_btn", on_click=controller.retry_summary)
            return
        st.markdown(_md(summary.overview))
        if summary.strengths:
            st.subheader(t("results.strengths"), anchor=False)
            st.markdown("\n".join(f"- {_md(item)}" for item in summary.strengths))
        if summary.problems:
            st.subheader(t("results.problems"), anchor=False)
            _advice_list(summary.problems)
        if summary.fit or summary.fit_improvements:
            st.subheader(t("results.fit"), anchor=False)
            if summary.fit:
                st.markdown(_md(summary.fit))
            if summary.fit_improvements:
                st.markdown(f"**{t('results.fit_improvements')}**")
                st.markdown("\n".join(f"- {_md(item)}" for item in summary.fit_improvements))
        if summary.other_positions:
            st.subheader(t("results.other_positions"), anchor=False)
            _advice_list(summary.other_positions)


def render(controller: InterviewController) -> None:
    state, t = controller.state, controller.t
    result = state.result
    st.title(t("results.title"))
    st.caption(t("question.position", title=position_title(controller)))
    st.html(EVALUATION_CSS)
    for i, ev in enumerate(result.evaluations):
        with st.container(border=True):
            st.markdown(f"**{i + 1}. {ev.question.text}**")
            show_code(ev.question)
            st.caption(t("results.your_answer"))
            st.text(ev.question.answer_as_text())  # typed by the candidate: shown as plain text
            st.html(render_evaluation_box(ev, t))

    with st.container(horizontal_alignment="center"):
        st.header(t("results.overall"), anchor=False, width="content")
    # Points received out of the points possible (10 per evaluated question); None renders "unavailable".
    score_card(result.total if result.max_total else None, result.max_total, translate=t)
    skipped = len(result.evaluations) - len(result.evaluated)
    if skipped:
        st.caption(t("results.not_evaluated", count=skipped))
    usage_panel(controller)
    if skipped:
        with st.container(horizontal_alignment="center"):
            st.button(t("results.evaluate_again"), key="evaluate_again_btn", on_click=controller.retry_evaluation)
    _summary(controller)

    with st.container(key="results_actions", horizontal=True, horizontal_alignment="center", gap="medium"):
        if not state.summary_pending:  # the PDF includes the summary: offer it once that is written (or failed)
            st.download_button(
                t("results.save_pdf"),
                data=controller.result_pdf(),
                file_name=t("results.pdf_file_name"),
                mime="application/pdf",
                key="save_pdf_btn",
                icon=":material/download:",
                on_click="ignore",  # downloading changes nothing: no rerun
            )
        st.button(t("results.again"), key="restart_btn", type="primary", on_click=controller.restart)

    if state.summary_pending:
        # The scores are already on the page; the summary is one more slow LLM call.
        st.html(loading_overlay(t("results.summary_making_title"), t("results.summary_making_message")))
        controller.summarize()
        st.rerun()
