import streamlit as st

from interview.controllers import InterviewController
from interview.views.components import loading_overlay


def render(controller: InterviewController) -> None:
    """Show the overlay first, then run the slow LLM call in the same script run.

    The overlay also hides the stale "No position entered" dialog, which Streamlit
    only removes once this run finishes.
    """
    position = controller.state.position
    target = "a general interview" if position.is_general else position.title
    st.html(loading_overlay("Preparing your interview", f"Generating questions for {target}…"))
    controller.load_questions()
    st.rerun()
