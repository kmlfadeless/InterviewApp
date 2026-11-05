import streamlit as st

from interview.controllers import InterviewController
from interview.views.components import loading_overlay


def render(controller: InterviewController) -> None:
    """Show the overlay first, then run the slow LLM call in the same script run.

    The overlay also hides the stale "No position entered" dialog, which Streamlit
    only removes once this run finishes.
    """
    position, t = controller.state.position, controller.t
    target = t("loading.general_target") if position.is_general else position.title
    st.html(loading_overlay(t("loading.title"), t("loading.message", target=target)))
    controller.load_questions()
    st.rerun()
