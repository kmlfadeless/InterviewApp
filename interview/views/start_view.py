import streamlit as st

from interview.controllers import InterviewController


@st.dialog("No position entered")
def _confirm_general_interview(controller: InterviewController) -> None:
    st.write(
        "You didn't enter a position, so the interview questions will be **general** "
        "rather than tailored to a specific role."
    )
    back_col, proceed_col = st.columns(2)
    if back_col.button("Go back", key="dialog_back", use_container_width=True):
        st.rerun()
    # A click inside a dialog only reruns the dialog, so the state change goes in on_click
    # and st.rerun() then closes the dialog with a full rerun.
    if proceed_col.button("Proceed", key="dialog_proceed", type="primary", use_container_width=True,
                          on_click=controller.confirm_general_interview):
        st.rerun()


def render(controller: InterviewController) -> None:
    state = controller.state
    st.title("💼 AI Interview")
    st.write(f"You will get {controller.question_count} interview questions, one at a time.")
    if state.error:
        st.error(f"Could not load questions: {state.error}")
    # `value` restores the name when we come back here after a failed attempt.
    name = st.text_input("Which position are you applying for?", key="position_input",
                         value=state.position.name, placeholder="e.g. Senior Python Developer")
    if st.button("Start interview", key="start_btn", type="primary"):
        if controller.start(name):
            _confirm_general_interview(controller)
        else:
            st.rerun()
