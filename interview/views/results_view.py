import streamlit as st

from interview.controllers import InterviewController
from interview.views.components import render_evaluation_box, score_card
from interview.views.components.evaluation_box import CSS as EVALUATION_CSS
from interview.views.question_view import position_title, show_code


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

    with st.container(horizontal_alignment="center"):
        st.button(t("results.again"), key="restart_btn", type="primary", on_click=controller.restart)
