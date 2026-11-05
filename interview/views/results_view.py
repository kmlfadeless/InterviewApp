import streamlit as st

from interview.controllers import InterviewController
from interview.models import Evaluation
from interview.views.components import score_card

# Per-question score (0–10) -> Streamlit colour name; first threshold reached wins.
SCORE_COLORS = [(7, "green"), (4, "orange"), (0, "red")]


def render(controller: InterviewController) -> None:
    state = controller.state
    result = state.result
    st.title("Interview results")
    st.caption(f"Position: {state.position.title}")
    for i, ev in enumerate(result.evaluations):
        color = next(c for threshold, c in SCORE_COLORS if ev.score >= threshold)
        with st.container(border=True):
            st.markdown(f"**{i + 1}. {ev.question.text}**")
            st.write(ev.question.answer_as_text())
            st.markdown(f":{color}[{ev.comment} — {ev.score}/{Evaluation.MAX_SCORE}]")

    with st.container(horizontal_alignment="center"):
        st.header("Overall score", anchor=False, width="content")
    score_card(result.percent)  # None (nothing evaluated) renders the "unavailable" state

    with st.container(horizontal_alignment="center"):
        st.button("Start interview again", key="restart_btn", type="primary", on_click=controller.restart)
