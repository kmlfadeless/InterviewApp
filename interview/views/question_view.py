import streamlit as st

from interview.controllers import InterviewController
from interview.models import AnswerLength, QuestionAbstract, QuestionText

# Room for the answer the interview asks for (start-page setting).
_ANSWER_HEIGHT = {AnswerLength.SHORT: 120, AnswerLength.STANDARD: 200, AnswerLength.DETAILED: 340}


def _answer_input(question: QuestionAbstract, key: str, label: str, height: int) -> None:
    """Render the input widget matching the question type."""
    if isinstance(question, QuestionText):
        # Recreated per question and pre-filled from the model, so answers survive navigation.
        st.text_area(label, value=question.answer, key=key, height=height)
        return
    raise TypeError(f"No input widget for {type(question).__name__}")


def position_title(controller: InterviewController) -> str:
    position = controller.state.position
    return controller.t("position.general") if position.is_general else position.title


def restart_link(controller: InterviewController) -> None:
    st.button(controller.t("question.restart"), key="restart_link", type="tertiary", on_click=controller.restart)


def render(controller: InterviewController) -> None:
    state, t = controller.state, controller.t
    interviewer = state.interviewer
    i, question = interviewer.index, interviewer.current
    answer_key = f"answer_{i}"

    st.caption(t("question.position", title=position_title(controller)))
    st.progress(i / interviewer.count, text=t("question.progress", number=i + 1, total=interviewer.count))
    st.subheader(f"{i + 1}. {question.text}")
    _answer_input(question, answer_key, t("question.answer_label"), _ANSWER_HEIGHT[state.settings.answer_length])

    # Callbacks run before the next rerun and read the widget's latest value from session state.
    def on_back() -> None:
        controller.go_back(st.session_state.get(answer_key))

    def on_next() -> None:
        controller.go_next(st.session_state.get(answer_key))

    left, right = st.columns(2)
    with left:
        if not interviewer.is_first:
            st.button(t("question.back"), key="back_btn", on_click=on_back)
    with right, st.container(horizontal_alignment="right"):
        st.button(t("question.finish" if interviewer.is_last else "question.next"), key="next_btn", type="primary",
                  on_click=on_next)

    notice = controller.pop_notice()
    if notice:
        st.warning(t(notice))

    st.divider()
    restart_link(controller)
