import streamlit as st

from interview.controllers import InterviewController
from interview.views.components import loading_overlay


def render(controller: InterviewController) -> None:
    """Show the overlay first, then evaluate the answers (slow LLM calls) in the same script run."""
    t = controller.t
    st.html(loading_overlay(t("evaluating.title"), t("evaluating.message", count=controller.state.interviewer.count)))
    controller.evaluate_answers()
    st.rerun()
