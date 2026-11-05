import streamlit as st

from interview.controllers import InterviewController
from interview.models import QuestionAbstract, QuestionText


def _answer_input(question: QuestionAbstract, key: str) -> None:
    """Render the input widget matching the question type."""
    if isinstance(question, QuestionText):
        # Recreated per question and pre-filled from the model, so answers survive navigation.
        st.text_area("Your answer", value=question.answer, key=key, height=200)
        return
    raise TypeError(f"No input widget for {type(question).__name__}")


def restart_link(controller: InterviewController) -> None:
    st.button("Restart the test interview", key="restart_link", type="tertiary", on_click=controller.restart)


def render(controller: InterviewController) -> None:
    state = controller.state
    interviewer = state.interviewer
    i, question = interviewer.index, interviewer.current
    answer_key = f"answer_{i}"

    st.caption(f"Position: {state.position.title}")
    st.progress(i / interviewer.count, text=f"Question {i + 1} of {interviewer.count}")
    st.subheader(f"{i + 1}. {question.text}")
    _answer_input(question, answer_key)

    # Callbacks run before the next rerun and read the widget's latest value from session state.
    def on_back() -> None:
        controller.go_back(st.session_state.get(answer_key))

    def on_next() -> None:
        controller.go_next(st.session_state.get(answer_key))

    left, right = st.columns(2)
    with left:
        if not interviewer.is_first:
            st.button("Back", key="back_btn", on_click=on_back)
    with right, st.container(horizontal_alignment="right"):
        st.button("Finish" if interviewer.is_last else "Next", key="next_btn", type="primary", on_click=on_next)

    notice = controller.pop_notice()
    if notice:
        st.warning(notice)

    st.divider()
    restart_link(controller)
