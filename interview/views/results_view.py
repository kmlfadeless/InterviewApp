import streamlit as st

from interview.controllers import InterviewController
from interview.models import Evaluation
from interview.views.components import score_card
from interview.views.question_view import position_title

# Per-question score (0–10) -> Streamlit colour name; first threshold reached wins.
SCORE_COLORS = [(7, "green"), (4, "orange"), (0, "red")]


def render(controller: InterviewController) -> None:
    state, t = controller.state, controller.t
    result = state.result
    st.title(t("results.title"))
    st.caption(t("question.position", title=position_title(controller)))
    for i, ev in enumerate(result.evaluations):
        color = next(c for threshold, c in SCORE_COLORS if ev.score >= threshold)
        with st.container(border=True):
            st.markdown(f"**{i + 1}. {ev.question.text}**")
            st.write(ev.question.answer_as_text())
            st.markdown(f":{color}[{ev.comment} — {ev.score}/{Evaluation.MAX_SCORE}]")

    with st.container(horizontal_alignment="center"):
        st.header(t("results.overall"), anchor=False, width="content")
    score_card(result.percent, translate=t)  # None (nothing evaluated) renders the "unavailable" state

    with st.container(horizontal_alignment="center"):
        st.button(t("results.again"), key="restart_btn", type="primary", on_click=controller.restart)
