"""AI Interview — Streamlit app.

Flow: start page -> 10 questions one by one -> results page with score.
"""

import streamlit as st

from interview.llm import NUM_QUESTIONS, generate_questions

DUMMY_SCORE = 85  # TODO: replace with real evaluation
DUMMY_COMMENT = "Good answer"

st.set_page_config(page_title="AI Interview", page_icon="💼", layout="centered")

st.html(
    """
    <style>
    .st-key-start_btn button, .st-key-restart_btn button {
        background-color: #16a34a; border-color: #16a34a; color: white;
    }
    .st-key-start_btn button:hover, .st-key-restart_btn button:hover {
        background-color: #15803d; border-color: #15803d; color: white;
    }
    </style>
    """
)


def reset() -> None:
    st.session_state.stage = "start"
    st.session_state.questions = []
    st.session_state.answers = []
    st.session_state.current = 0


if "stage" not in st.session_state:
    reset()


def score_color(score: int) -> str:
    if score >= 75:
        return "#16a34a"  # green
    if score >= 50:
        return "#eab308"  # yellow
    return "#dc2626"  # red


def score_circle(score: int) -> str:
    radius = 70
    circumference = 2 * 3.14159 * radius
    offset = circumference * (1 - score / 100)
    color = score_color(score)
    return f"""
    <style>
    @keyframes fill-ring {{ from {{ stroke-dashoffset: {circumference:.1f}; }} }}
    @keyframes pulse-ring {{ 0%,100% {{ transform: scale(1); }} 50% {{ transform: scale(1.03); }} }}
    .score-wrap {{ display:flex; justify-content:center; padding:1rem 0; }}
    .score-svg {{ animation: pulse-ring 3s ease-in-out 1.6s infinite; }}
    .score-ring {{ animation: fill-ring 1.6s ease-out; }}
    </style>
    <div class="score-wrap">
      <svg class="score-svg" width="180" height="180" viewBox="0 0 180 180">
        <circle cx="90" cy="90" r="{radius}" fill="none" stroke="rgba(128,128,128,0.2)" stroke-width="14"/>
        <circle class="score-ring" cx="90" cy="90" r="{radius}" fill="none" stroke="{color}"
                stroke-width="14" stroke-linecap="round"
                stroke-dasharray="{circumference:.1f}" stroke-dashoffset="{offset:.1f}"
                transform="rotate(-90 90 90)"/>
        <text x="90" y="98" text-anchor="middle" font-size="30" font-weight="700"
              fill="{color}" font-family="sans-serif">{score}/100</text>
      </svg>
    </div>
    """


# ---------- Pages ----------

def start_page() -> None:
    st.title("💼 AI Interview")
    st.write(f"You will get {NUM_QUESTIONS} random interview questions, one at a time.")
    if st.button("Start interview", key="start_btn", type="primary"):
        with st.spinner("Preparing your questions..."):
            try:
                st.session_state.questions = generate_questions()
            except Exception as exc:  # noqa: BLE001 — surface any API error to the user
                st.error(f"Could not load questions: {exc}")
                return
        st.session_state.answers = []
        st.session_state.current = 0
        st.session_state.stage = "question"
        st.rerun()


def question_page() -> None:
    i = st.session_state.current
    question = st.session_state.questions[i]
    st.progress(i / NUM_QUESTIONS, text=f"Question {i + 1} of {NUM_QUESTIONS}")
    st.subheader(f"{i + 1}. {question}")
    answer = st.text_area("Your answer", key=f"answer_{i}", height=200)
    if st.button("Next question", type="primary"):
        if not answer.strip():
            st.warning("Please write an answer before continuing.")
            return
        st.session_state.answers.append(answer.strip())
        st.session_state.current += 1
        if st.session_state.current >= NUM_QUESTIONS:
            st.session_state.stage = "results"
        st.rerun()


def results_page() -> None:
    st.title("Interview results")
    for i, (q, a) in enumerate(zip(st.session_state.questions, st.session_state.answers)):
        with st.container(border=True):
            st.markdown(f"**{i + 1}. {q}**")
            st.write(a)
            st.markdown(f":green[{DUMMY_COMMENT}]")

    st.header("Overall score")
    st.html(score_circle(DUMMY_SCORE))

    if st.button("Start interview again", key="restart_btn", type="primary"):
        for key in [k for k in st.session_state if str(k).startswith("answer_")]:
            del st.session_state[key]
        reset()
        st.rerun()


PAGES = {"start": start_page, "question": question_page, "results": results_page}
PAGES[st.session_state.stage]()
