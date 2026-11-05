"""UI flows through Streamlit's AppTest, with the LLM call patched out."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

from interview.controllers import Stage
from interview.models import Language
from interview.services.question_generator import QuestionGenerator

APP = str(Path(__file__).resolve().parents[1] / "app.py")
COUNT = QuestionGenerator.DEFAULT_COUNT
QUESTIONS = json.dumps([f"Question {i + 1}?" for i in range(COUNT)])


@pytest.fixture
def llm():
    with patch("interview.services.openrouter.OpenRouterConnector.complete", return_value=QUESTIONS) as mock:
        yield mock


@pytest.fixture
def at(llm):
    app = AppTest.from_file(APP, default_timeout=30)
    app.run()
    assert not app.exception
    return app


def _state(at):
    return at.session_state.app_state


def _start(at, name="Python Developer"):
    at.text_input(key="position_input").input(name)
    at.button(key="start_btn").click().run()
    if _state(at).stage == Stage.LOADING:
        at.run()


def test_start_page_renders(at):
    assert _state(at).stage == Stage.START
    assert at.title[0].value.endswith("AI Interview")
    assert at.button(key="start_btn").label == "Start interview"


def test_full_interview_flow(at, llm):
    _start(at)
    assert _state(at).stage == Stage.QUESTION
    assert at.subheader[0].value == "1. Question 1?"
    assert "Python Developer" in llm.call_args.args[1]

    for i in range(COUNT):
        at.text_area(key=f"answer_{i}").input(f"Answer {i}")
        at.button(key="next_btn").click().run()
        assert not at.exception

    state = _state(at)
    assert state.stage == Stage.RESULTS
    assert at.title[0].value == "Interview results"
    assert [q.answer for q in state.interviewer.questions] == [f"Answer {i}" for i in range(COUNT)]

    at.button(key="restart_btn").click().run()
    assert _state(at).stage == Stage.START


def test_empty_answer_shows_warning(at):
    _start(at)
    at.button(key="next_btn").click().run()
    assert _state(at).interviewer.index == 0
    assert at.warning[0].value == "Please write an answer before continuing."


def test_back_keeps_answers(at):
    _start(at)
    at.text_area(key="answer_0").input("First answer")
    at.button(key="next_btn").click().run()
    at.button(key="back_btn").click().run()
    assert _state(at).interviewer.index == 0
    assert at.text_area(key="answer_0").value == "First answer"


def test_generation_error_returns_to_start(at, llm):
    llm.side_effect = RuntimeError("API down")
    _start(at)
    assert _state(at).stage == Stage.START
    assert "API down" in at.error[0].value


def test_language_switch_translates_ui_and_prompt(at, llm):
    at.button(key="lang_de").click().run()
    assert _state(at).language is Language.GERMAN
    assert at.button(key="start_btn").label != "Start interview"
    _start(at)
    assert "German" in llm.call_args.args[0]
    assert "lang_de" not in [b.key for b in at.button]  # switcher only on the start page
