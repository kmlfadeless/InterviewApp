from collections.abc import Callable
from typing import Any

import streamlit as st

from interview.controllers import InterviewController
from interview.models import AnswerLength, QuestionAbstract, QuestionChoice, QuestionText
from interview.views.components import escape_markdown

# Room for the answer the interview asks for (start-page setting; super easy has no text answers).
_ANSWER_HEIGHT = {
    AnswerLength.SUPER_EASY: 120,
    AnswerLength.SHORT: 120,
    AnswerLength.STANDARD: 200,
    AnswerLength.DETAILED: 340,
}


def _answer_input(
    question: QuestionAbstract, key: str, label: str, height: int, t: Callable[..., str]
) -> Callable[[], Any]:
    """Render the input widget matching the question type. Returns a function that reads the raw answer from the
    widget state (used by the Back/Next callbacks). Widgets are recreated per question and pre-filled from the model,
    so answers survive navigation."""
    if isinstance(question, QuestionText):
        st.text_area(label, value=question.answer, key=key, height=height)
        return lambda: st.session_state.get(key)
    if isinstance(question, QuestionChoice):
        # Options are written by the LLM: escaped, so widgets show them as plain text.
        labels = [escape_markdown(option, keep_code=True) for option in question.options]
        chosen = question.normalize(question.answer)
        with st.container(key="answer_options"):  # styles.py: bigger option text
            if question.multiple:
                st.caption(t("question.choose_many"))
                for j, option in enumerate(labels):
                    st.checkbox(option, value=j in chosen, key=f"{key}_{j}")
                return lambda: [j for j in range(len(labels)) if st.session_state.get(f"{key}_{j}")]
            st.radio(
                t("question.choose_one"),
                options=list(range(len(labels))),
                format_func=labels.__getitem__,
                index=chosen[0] if chosen else None,
                key=key,
            )
        return lambda: st.session_state.get(key)
    raise TypeError(f"No input widget for {type(question).__name__}")


def show_code(question: QuestionAbstract) -> None:
    """The code a code-review question is about (LLM-written: `st.code` shows it as plain code)."""
    if question.snippet:
        st.code(question.snippet.code, language=question.snippet.language.lower() or None)


def position_title(controller: InterviewController) -> str:
    return controller.position_title()


def restart_link(controller: InterviewController) -> None:
    with st.container(horizontal_alignment="center"):
        st.button(controller.t("question.restart"), key="restart_link", type="tertiary", on_click=controller.restart)


def render(controller: InterviewController) -> None:
    state, t = controller.state, controller.t
    interviewer = state.interviewer
    i, question = interviewer.index, interviewer.current
    answer_key = f"answer_{i}"

    st.caption(t("question.position", title=position_title(controller)))
    st.progress(i / interviewer.count, text=t("question.progress", number=i + 1, total=interviewer.count))
    st.subheader(f"{i + 1}. {question.text}")
    show_code(question)
    read_answer = _answer_input(
        question, answer_key, t("question.answer_label"), _ANSWER_HEIGHT[state.settings.answer_length], t
    )

    # Callbacks run before the next rerun and read the widget's latest value from session state.
    def on_back() -> None:
        controller.go_back(read_answer())

    def on_next() -> None:
        controller.go_next(read_answer())

    left, right = st.columns(2)
    with left:
        if not interviewer.is_first:
            st.button(t("question.back"), key="back_btn", on_click=on_back)
    with right, st.container(horizontal_alignment="right"):
        st.button(
            t("question.finish" if interviewer.is_last else "question.next"),
            key="next_btn",
            type="primary",
            on_click=on_next,
        )

    notice = controller.pop_notice()
    if notice:
        st.warning(t(notice))

    st.divider()
    restart_link(controller)
