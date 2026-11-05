"""AI Interview — Streamlit entry point.

Flow: position + start -> N questions (Back / Next / Finish) -> results with score.
Business logic lives in the `interview` package; this file only renders screens.
"""

import streamlit as st

from interview import AnswerEvaluator, Interviewer, Position, QuestionAbstract, QuestionText
from ui.components import GLOBAL_CSS, loading_overlay
from ui.score_card import score_card

st.set_page_config(page_title="AI Interview", page_icon="💼", layout="centered")
st.html(GLOBAL_CSS)

SCORE_COLORS = [(7, "green"), (4, "orange"), (0, "red")]  # per-question score (0-10) -> colour


def reset() -> None:
    for key in [k for k in st.session_state if str(k).startswith("answer_")]:
        del st.session_state[key]
    st.session_state.pop("position_input", None)
    st.session_state.stage = "start"
    st.session_state.position = Position()
    st.session_state.interviewer = None
    st.session_state.result = None
    st.session_state.start_error = None


if "stage" not in st.session_state:
    reset()


def restart_link() -> None:
    if st.button("Restart the test interview", key="restart_link", type="tertiary"):
        reset()
        st.rerun()


# ---------- Start ----------

@st.dialog("No position entered")
def confirm_general_interview() -> None:
    st.write(
        "You didn't enter a position, so the interview questions will be **general** "
        "rather than tailored to a specific role."
    )
    back_col, proceed_col = st.columns(2)
    if back_col.button("Go back", key="dialog_back", use_container_width=True):
        st.rerun()
    # on_click runs before the next script run, so the stage switches even on a full rerun.
    if proceed_col.button("Proceed", key="dialog_proceed", type="primary", use_container_width=True,
                          on_click=lambda: st.session_state.update(stage="loading")):
        st.rerun()


def start_page() -> None:
    st.title("💼 AI Interview")
    st.write("You will get 10 interview questions, one at a time.")
    if st.session_state.start_error:
        st.error(f"Could not load questions: {st.session_state.start_error}")
    # `value` restores the name if we come back here after a failed attempt.
    name = st.text_input("Which position are you applying for?", key="position_input",
                         value=st.session_state.position.name,
                         placeholder="e.g. Senior Python Developer")
    if st.button("Start interview", key="start_btn", type="primary"):
        st.session_state.position = Position(name=name)
        st.session_state.start_error = None
        if st.session_state.position.is_general:
            confirm_general_interview()
        else:
            st.session_state.stage = "loading"
            st.rerun()


def loading_page() -> None:
    """Generates the questions behind a full-screen progress overlay.

    This runs in its own script run so the overlay (which also hides the now-stale
    "No position entered" dialog) is on screen before the slow LLM call starts.
    """
    position = st.session_state.position
    target = "a general interview" if position.is_general else position.title
    st.html(loading_overlay("Preparing your interview", f"Generating questions for {target}…"))
    interviewer = Interviewer()
    try:
        interviewer.prepare(position)
    except Exception as exc:  # noqa: BLE001 — surface any API error on the start page
        st.session_state.start_error = str(exc)
        st.session_state.stage = "start"
    else:
        st.session_state.interviewer = interviewer
        st.session_state.stage = "question"
    st.rerun()


# ---------- Questions ----------

def answer_input(question: QuestionAbstract, i: int):
    """Render the input widget matching the question type and return the raw answer."""
    if isinstance(question, QuestionText):
        # Recreated per question and pre-filled from the question, so answers survive navigation.
        return st.text_area("Your answer", value=question.answer, key=f"answer_{i}", height=200)
    raise TypeError(f"No input widget for {type(question).__name__}")


def question_page() -> None:
    interviewer: Interviewer = st.session_state.interviewer
    i, question = interviewer.index, interviewer.current
    total = len(interviewer.questions)
    st.caption(f"Position: {st.session_state.position.title}")
    st.progress(i / total, text=f"Question {i + 1} of {total}")
    st.subheader(f"{i + 1}. {question.text}")
    answer = answer_input(question, i)

    left, right = st.columns(2)
    with left:
        back = not interviewer.is_first and st.button("Back", key="back_btn")
    with right, st.container(horizontal_alignment="right"):
        forward = st.button("Finish" if interviewer.is_last else "Next", key="next_btn", type="primary")

    if back:
        question.set_answer(answer)
        interviewer.back()
        st.rerun()
    if forward:
        error = question.validate(answer)
        if error:
            st.warning(error)
        else:
            question.set_answer(answer)
            if interviewer.is_last:
                st.session_state.result = AnswerEvaluator().evaluate_all(
                    interviewer.questions, st.session_state.position
                )
                st.session_state.stage = "results"
            else:
                interviewer.next()
            st.rerun()

    st.divider()
    restart_link()


# ---------- Results ----------

def results_page() -> None:
    result = st.session_state.result
    st.title("Interview results")
    st.caption(f"Position: {st.session_state.position.title}")
    for i, ev in enumerate(result.evaluations):
        color = next(c for threshold, c in SCORE_COLORS if ev.score >= threshold)
        with st.container(border=True):
            st.markdown(f"**{i + 1}. {ev.question.text}**")
            st.write(ev.question.answer_as_text())
            st.markdown(f":{color}[{ev.comment} — {ev.score}/{AnswerEvaluator.MAX_SCORE}]")

    st.header("Overall score")
    # The card works on a 0–100 scale; with no evaluations there is no score to show.
    score_card(result.percent if result.evaluations else None)

    with st.container(horizontal_alignment="center"):
        if st.button("Start interview again", key="restart_btn", type="primary"):
            reset()
            st.rerun()


PAGES = {"start": start_page, "loading": loading_page, "question": question_page, "results": results_page}
PAGES[st.session_state.stage]()
