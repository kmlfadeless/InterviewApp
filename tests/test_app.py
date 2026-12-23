"""UI flows through Streamlit's AppTest, with the LLM call patched out."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from interview.controllers import Stage
from interview.errors import BudgetExceededError
from interview.models import Advice, AnswerLength, InterviewSettings, InterviewSummary, Language, LlmModel, Position
from interview.services import OpenRouterConnector, WebPage, WebPageFetcher
from interview.views.start_view import _SETTING_KEYS
from tests.conftest import make_pdf

APP = str(Path(__file__).resolve().parents[1] / "app.py")
GREENHOUSE_URL = "https://job-boards.greenhouse.io/acme/jobs/123456"
DEFAULTS = InterviewSettings()
COUNT = DEFAULTS.total(has_cv=False)  # hard + soft skills
QUESTIONS = json.dumps(
    {
        "cv": [f"CV question {i + 1}?" for i in range(DEFAULTS.cv_questions)],
        "hard": [f"Question {i + 1}?" for i in range(DEFAULTS.hard_questions)],
        "soft": [f"Question {DEFAULTS.hard_questions + i + 1}?" for i in range(DEFAULTS.soft_questions)],
    }
)


EVALUATION = json.dumps(
    {
        "score": 6,
        "explanation": "Partly right.",
        "mistakes": [{"wrong": "X", "correct": "Y"}],
        "expected_answer": "More detail.",
    }
)


SUMMARY = json.dumps(
    {
        "overview": "A solid start with gaps in depth.",
        "strengths": ["Clear structure"],
        "problems": [{"title": "Answers stay theoretical", "advice": "Add one example from your own work."}],
        "fit": "Fits the backend part well.",
        "fit_improvements": ["Learn `asyncio`."],
        "other_positions": [{"title": "QA Automation Engineer", "advice": "Uses your testing experience."}],
    }
)
SUMMARY_PREFIX = "Summarise this practice job interview"


def _summary_calls(llm):
    return [c for c in llm.call_args_list if c.args[1].startswith(SUMMARY_PREFIX)]


def _evaluation_calls(llm):
    return [c for c in llm.call_args_list if "Candidate's answer" in c.args[1] and c not in _summary_calls(llm)]


def _reply(system, user, temperature=1.0, max_tokens=None):
    """Summary calls get a summary, evaluation calls an evaluation, everything else the question list."""
    if user.startswith(SUMMARY_PREFIX):
        return SUMMARY
    return EVALUATION if "Candidate's answer" in user else QUESTIONS


@pytest.fixture
def llm():
    with patch("interview.services.openrouter.OpenRouterConnector.complete", side_effect=_reply) as mock:
        yield mock


@pytest.fixture
def at(llm):
    app = AppTest.from_file(APP, default_timeout=30)
    app.run()
    assert not app.exception
    return app


def _state(at):
    return at.session_state.app_state


def _pin_stale_settings(at):
    """Start -> loading -> question reruns happen inside one AppTest run, so the tree keeps the start page's settings
    sliders as stale elements (a browser drops them). Their widget state is gone, and AppTest reads it when sending
    the next run: pin their values so it doesn't have to."""
    settings = _state(at).settings
    values = {key: getattr(settings, name) for name, key in _SETTING_KEYS.items()}
    for widget in list(at.slider) + list(at.select_slider):
        if widget.key in values:
            widget.set_value(values[widget.key])


def _start(at, name="Python Developer"):
    at.text_input(key="position_input").input(name)
    at.button(key="start_btn").click().run()
    if _state(at).stage == Stage.LOADING:
        at.run()
    if _state(at).stage != Stage.START:
        _pin_stale_settings(at)


def test_start_page_renders(at):
    assert _state(at).stage == Stage.START
    assert at.title[0].value.endswith("AI Interview")
    assert at.button(key="start_btn").label == "Start interview"


def test_footer_links_the_legal_pages(at):
    footer = " ".join(m.value for m in at.markdown if "lozhkin.dev/legal-notice/" in m.value)
    assert "[Made by Kostiantyn Lozhkin](https://lozhkin.dev/)" in footer
    assert "[Privacy](?page=privacy&lang=en)" in footer
    assert "[Terms of use](?page=terms&lang=en)" in footer


@pytest.mark.parametrize(
    ("page", "lang", "heading", "other"),
    [
        ("privacy", "de", "# Datenschutzerklärung", "[English](?page=privacy&lang=en)"),
        ("privacy", "en", "# Privacy notice", "[Deutsch](?page=privacy&lang=de)"),
        ("terms", "de", "# Nutzungsbedingungen", "[English](?page=terms&lang=en)"),
        ("terms", "en", "# Terms of use", "[Deutsch](?page=terms&lang=de)"),
        ("terms", "xx", "# Terms of use", "[Deutsch](?page=terms&lang=de)"),
    ],
)
def test_legal_pages(llm, page, lang, heading, other):
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["page"] = page
    at.query_params["lang"] = lang
    at.run()
    assert not at.exception
    texts = [m.value for m in at.markdown]
    assert any(text.startswith(heading) for text in texts)
    assert other in texts
    assert not at.button  # no app, no session data on these pages
    llm.assert_not_called()


def test_full_interview_flow(at, llm):
    _start(at)
    assert _state(at).stage == Stage.QUESTION
    assert at.subheader[0].value == "1. Question 1?"
    assert "Python Developer" in llm.call_args.args[1]

    for i in range(COUNT):
        at.text_area(key=f"answer_{i}").input("test" if i == 0 else f"Answer {i}")
        at.button(key="next_btn").click().run()
        assert not at.exception
    if _state(at).stage == Stage.EVALUATING:
        at.run()

    state = _state(at)
    assert state.stage == Stage.RESULTS
    assert at.title[0].value == "Interview results"
    assert [q.answer for q in state.interviewer.questions] == ["test"] + [f"Answer {i}" for i in range(1, COUNT)]
    evaluations = state.result.evaluations
    assert evaluations[0].comment.startswith("Test answer")
    assert all(e.score == 6 and e.comment == "Partly right." for e in evaluations[1:])
    assert state.result.max_total == 10 * COUNT
    assert len(_evaluation_calls(llm)) == COUNT - 1  # no LLM call for the "test" answer
    assert len(_summary_calls(llm)) == 1
    assert any(m.value.startswith("A solid start with gaps in depth") for m in at.markdown)
    assert any(h.value == "Summary and advice" for h in at.header)
    assert any("QA Automation Engineer" in m.value for m in at.markdown)
    assert not any(s.value == "Your experience and this position" for s in at.subheader)  # no CV: no comparison
    save_pdf = at.get("download_button")
    assert len(save_pdf) == 1 and save_pdf[0].proto.label == "Save results as PDF"

    at.button(key="restart_btn").click().run()
    assert _state(at).stage == Stage.START


def test_typed_description_goes_to_the_prompt(at, llm):
    field = at.text_area(key="description_input")
    assert not field.disabled
    field.input("Build REST APIs with Django and PostgreSQL.")
    _start(at)
    assert _state(at).stage == Stage.QUESTION
    assert _state(at).position.description == "Build REST APIs with Django and PostgreSQL."
    assert "Build REST APIs with Django and PostgreSQL." in llm.call_args_list[0].args[1]


def test_detected_position_locks_description(at):
    _state(at).job_url = "https://example.com/job"
    _state(at).detected_position = Position(
        name="Backend Developer", source_url="https://example.com/job", summary="Builds APIs.", requirements=["Python"]
    )
    at.run()
    assert not at.exception
    field = at.text_area(key="description_detected")
    assert field.disabled
    assert "Builds APIs." in field.value and "Requirements:\n• Python" in field.value
    assert not [w for w in at.text_area if w.key == "description_input"]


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
    assert "API down" not in at.error[0].value  # internal details are never shown


def test_language_switch_translates_ui_and_prompt(at, llm):
    at.button(key="lang_de").click().run()
    assert _state(at).language is Language.GERMAN
    assert at.button(key="start_btn").label != "Start interview"
    _start(at)
    assert "German" in llm.call_args.args[0]
    assert "lang_de" not in [b.key for b in at.button]  # switcher only on the start page


# ---------- settings ----------


def test_model_cards_choose_the_llm():
    models = []  # the model of the connector each LLM call went through

    def reply(self, system, user, temperature=1.0, max_tokens=None):
        models.append(self.model)
        return _reply(system, user, temperature)

    with patch.object(OpenRouterConnector, "complete", autospec=True, side_effect=reply):
        at = AppTest.from_file(APP, default_timeout=30)
        at.run()

        def chosen():
            return [m for m in LlmModel if at.button(key=f"model_{m.key}").proto.type == "primary"]

        assert chosen() == [LlmModel.default()]
        at.button(key="model_mistral").click().run()
        assert _state(at).model == LlmModel.MISTRAL
        assert chosen() == [LlmModel.MISTRAL]
        _start(at)
    assert _state(at).stage == Stage.QUESTION
    assert models == [LlmModel.MISTRAL.value]


def test_settings_sliders_change_the_interview(at, llm):
    assert at.slider(key="cv_questions_slider").disabled  # no CV yet
    at.slider(key="hard_questions_slider").set_value(1)
    at.slider(key="soft_questions_slider").set_value(1)
    at.select_slider(key="answer_length_slider").set_value(AnswerLength.SHORT).run()
    assert not at.exception
    assert _state(at).settings == InterviewSettings(
        cv_questions=DEFAULTS.cv_questions, hard_questions=1, soft_questions=1, answer_length=AnswerLength.SHORT
    )
    assert any(c.value == "A few sentences per answer." for c in at.caption)

    _start(at)
    assert _state(at).interviewer.count == 2
    user_prompt = llm.call_args.args[1]
    assert "1 hard-skill questions" in user_prompt and "SHORT answers" in user_prompt


def test_code_review_slider_follows_hard_skills(at, monkeypatch):
    # Streamlit reports this warning only once per process. Reset it so another
    # AppTest cannot hide a regression in this flow.
    monkeypatch.setattr("streamlit.elements.lib.policies._shown_default_value_warning", False)
    at.slider(key="hard_questions_slider").set_value(4)
    at.slider(key="code_review_slider").set_value(3).run()
    assert _state(at).settings.code_review_questions == 3
    assert not at.warning
    at.slider(key="hard_questions_slider").set_value(2).run()
    assert not at.exception
    slider = at.slider(key="code_review_slider")
    assert slider.max == 2 and slider.value == 2
    assert not at.warning
    assert _state(at).settings.code_review_questions == 2
    at.slider(key="hard_questions_slider").set_value(0).run()
    assert at.slider(key="code_review_slider").disabled and at.slider(key="code_review_slider").value == 0
    assert not at.warning
    at.slider(key="hard_questions_slider").set_value(4).run()
    assert at.slider(key="code_review_slider").value == 0
    assert not at.exception
    assert not at.warning


CHOICE_QUESTIONS = json.dumps(
    {
        "hard": [
            {
                "question": "Which keyword defines a function?",
                "options": ["def", "func", "lambda x"],
                "correct": [0],
                "multiple": False,
                "explanation": "def defines a function.",
            }
        ],
        "code_review": [
            {
                "question": "What is wrong here?",
                "language": "python",
                "code": "def f(x):\n    return x/0",
                "options": ["Division by zero", "Missing docstring", "Wrong indentation"],
                "correct": [0, 1],
                "multiple": True,
                "explanation": "x/0 always fails; no docstring.",
            }
        ],
    }
)


def test_super_easy_interview_with_choices_and_code_review(at, llm):
    llm.side_effect = lambda system, user, temperature=1.0, max_tokens=None: (
        EVALUATION if "Candidate's answer" in user else CHOICE_QUESTIONS
    )
    at.slider(key="hard_questions_slider").set_value(2)
    at.slider(key="code_review_slider").set_value(1)
    at.slider(key="soft_questions_slider").set_value(0)
    at.select_slider(key="answer_length_slider").set_value(AnswerLength.SUPER_EASY).run()
    assert any(c.value == "No writing: choose the right option(s) for each question." for c in at.caption)
    _start(at)
    assert "multiple-choice format" in llm.call_args.args[1]

    radio = at.radio(key="answer_0")
    assert radio.options == ["def", "func", "lambda x"] and not [w for w in at.text_area if w.key == "answer_0"]
    at.button(key="next_btn").click().run()
    assert at.warning[0].value == "Please choose an answer before continuing."
    at.radio(key="answer_0").set_value(0)
    at.button(key="next_btn").click().run()

    assert at.code[0].value == "def f(x):\n    return x/0"
    at.checkbox(key="answer_1_0").check()
    at.checkbox(key="answer_1_2").check()
    at.button(key="next_btn").click().run()
    if _state(at).stage == Stage.EVALUATING:
        at.run()
    assert not at.exception

    result = _state(at).result
    assert [e.score for e in result.evaluations] == [10, 0]  # one right, one wrong: 1 - 1 of 2 correct
    assert result.evaluations[1].comment.startswith("Not correct.")
    assert not _evaluation_calls(llm)  # scored without the LLM


def test_no_questions_disables_start(at):
    at.slider(key="hard_questions_slider").set_value(0)
    at.slider(key="soft_questions_slider").set_value(0).run()
    assert at.button(key="start_btn").disabled
    assert at.warning[0].value == "Choose at least one question."


# ---------- CV ----------

CV_REPLY = json.dumps(
    {
        "status": "cv",
        "cv_language": "German",
        "summary": "Backend developer.",
        "skills": [{"name": "Python", "level": "Expert, ~8 years"}],
        "tech_stack": ["Django"],
        "red_flags": ["Gap 2020-2021"],
    }
)


MATCH_REPLY = json.dumps({"score": 64, "summary": "Good Python, little cloud."})


def _cv_reply(system, user, temperature=1.0, max_tokens=None):
    if user.startswith("CV text:"):
        return CV_REPLY
    if user.startswith("Rate how well this CV matches"):
        return MATCH_REPLY
    return _reply(system, user)


def _upload_cv(at, llm):
    """AppTest can't drive `st.file_uploader`: do what its on_change callback does, then let the app analyse."""
    llm.side_effect = _cv_reply
    at.session_state.app_state.cv_name = "cv.pdf"
    at.session_state.app_state.cv_consent = True
    at.session_state.app_state.cv_data = make_pdf("Jane Doe Python developer since 2016")
    at.session_state.app_state.cv_pending = True
    at.run()
    assert not at.exception


def test_cv_upload_shows_profile_and_adds_questions(at, llm):
    _upload_cv(at, llm)
    state = _state(at)
    assert state.candidate_profile.red_flags == ["Gap 2020-2021"]
    assert not at.slider(key="cv_questions_slider").disabled
    assert any("CV analysed: cv" in m.value for m in at.markdown)
    assert any("Python" in m.value and "Expert" in m.value for m in at.markdown)

    _start(at)
    assert _state(at).interviewer.count == COUNT + 2
    assert at.subheader[0].value == "1. CV question 1?"
    user_prompt = llm.call_args.args[1]
    assert "Python: Expert, ~8 years" in user_prompt and "Gap 2020-2021" in user_prompt
    assert "2 questions about the experience the candidate's CV claims" in user_prompt


def test_cv_can_be_removed(at, llm):
    _upload_cv(at, llm)
    at.button(key="clear_cv_btn").click().run()
    assert _state(at).candidate_profile is None
    assert "clear_cv_btn" not in [b.key for b in at.button]


def _matches(llm):
    return [c for c in llm.call_args_list if c.args[1].startswith("Rate how well this CV matches")]


def test_cv_without_title_is_not_matched(at, llm):
    _upload_cv(at, llm)
    assert _matches(llm) == []
    assert any("Enter a job title or a link" in c.value for c in at.caption)


def test_cv_with_typed_title_shows_approximate_match(at, llm):
    _upload_cv(at, llm)
    at.text_input(key="position_input").input("Python Developer").run()
    if _state(at).cv_match is None:
        at.run()
    assert not at.exception
    assert _state(at).cv_match.score == 64 and _state(at).cv_match.approximate
    assert len(_matches(llm)) == 1
    assert any("Very approximate" in i.value for i in at.info)
    assert any(s.value == "How well your CV matches the position" for s in at.subheader)
    at.run()
    assert len(_matches(llm)) == 1  # not recomputed for the same title


DETECTION_REPLY = json.dumps({"status": "found", "title": "Backend Developer", "summary": "Builds APIs."})


def _step(user):
    """Which step of the app an LLM request belongs to, judged from its user prompt."""
    for prefix, step in (
        (SUMMARY_PREFIX, "summary"),
        ("URL:", "job link"),
        ("CV text:", "CV analysis"),
        ("Rate how well this CV matches", "CV match"),
    ):
        if user.startswith(prefix):
            return step
    return "evaluation" if "Candidate's answer" in user else "questions"


@pytest.mark.parametrize("model", list(LlmModel))
def test_chosen_model_is_used_by_every_llm_step(model):
    """Every request to OpenRouter — job link, CV analysis, CV match, questions, evaluation, summary — goes to the
    chosen model."""
    calls = []  # (step, model of the connector the request went through)
    replies = {
        "job link": DETECTION_REPLY,
        "CV analysis": CV_REPLY,
        "CV match": MATCH_REPLY,
        "questions": QUESTIONS,
        "evaluation": EVALUATION,
        "summary": SUMMARY,
    }

    def reply(self, system, user, temperature=1.0, max_tokens=None):
        calls.append((_step(user), self.model))
        return replies[_step(user)]

    page = WebPage(url=GREENHOUSE_URL, title="Backend Developer", text="We hire a backend developer.")
    llm = patch.object(OpenRouterConnector, "complete", autospec=True, side_effect=reply)
    with llm, patch.object(WebPageFetcher, "fetch", return_value=page):
        at = AppTest.from_file(APP, default_timeout=30)
        at.run()
        at.button(key=f"model_{model.key}").click().run()

        at.text_input(key="job_url_input").input(GREENHOUSE_URL)
        at.button(key="fetch_url_btn").click().run()  # detection behind the overlay, then a rerun
        assert _state(at).detected_title == "Backend Developer"

        state = _state(at)  # what the CV uploader's callback does (AppTest can't drive st.file_uploader)
        state.cv_consent = True
        state.cv_name, state.cv_data, state.cv_pending = "cv.pdf", make_pdf("Jane Doe Python developer"), True
        at.run()  # CV analysis, then the CV match against the detected position
        if _state(at).cv_match is None:
            at.run()
        assert _state(at).cv_match is not None

        at.button(key="start_btn").click().run()
        if _state(at).stage == Stage.LOADING:
            at.run()
        _pin_stale_settings(at)
        i = 0
        while _state(at).stage == Stage.QUESTION:
            at.text_area(key=f"answer_{i}").input(f"Answer {i}")
            at.button(key="next_btn").click().run()
            i += 1
        if _state(at).stage == Stage.EVALUATING:
            at.run()
        assert not at.exception
        assert _state(at).stage == Stage.RESULTS

    assert {step for step, _ in calls} == set(replies)  # every LLM step ran...
    assert {used for _, used in calls} == {model.value}  # ...and each request went to the chosen model


def test_failed_summary_shows_warning_and_can_be_retried(at, llm):
    def failing(system, user, temperature=1.0, max_tokens=None):
        if user.startswith(SUMMARY_PREFIX):
            raise RuntimeError("API down")
        return _reply(system, user, temperature)

    llm.side_effect = failing
    _start(at)
    while _state(at).stage == Stage.QUESTION:
        i = _state(at).interviewer.index
        at.text_area(key=f"answer_{i}").input(f"Answer {i}")
        at.button(key="next_btn").click().run()
    if _state(at).stage == Stage.EVALUATING:
        at.run()
    assert not at.exception
    assert _state(at).summary is None and _state(at).result.total > 0  # the scores are still there
    assert any("Could not write the summary right now." in w.value for w in at.warning)
    assert not any("API down" in w.value for w in at.warning)  # internal details are never shown

    llm.side_effect = _reply
    at.button(key="summary_retry_btn").click().run()
    assert _state(at).summary.overview == "A solid start with gaps in depth."
    assert not at.warning


def test_summary_with_cv_comparison_is_rendered(at, llm):
    _start(at)
    while _state(at).stage == Stage.QUESTION:
        i = _state(at).interviewer.index
        at.text_area(key=f"answer_{i}").input(f"Answer {i}")
        at.button(key="next_btn").click().run()
    if _state(at).stage == Stage.EVALUATING:
        at.run()
    _state(at).summary = InterviewSummary(
        language=Language.ENGLISH,
        overview="Overview *text*",
        strengths=["Clear structure"],
        problems=[Advice("No examples", "Describe a real project.")],
        fit="Your Django experience matches.",
        fit_improvements=["Learn `asyncio`."],
        other_positions=[Advice("QA Engineer", "Uses your testing background.")],
    )
    at.run()
    assert not at.exception
    subheaders = [h.value for h in at.subheader]
    assert subheaders[-4:] == [
        "What went well",
        "Common problems and how to fix them",
        "Your experience and this position",
        "Positions that may also suit you",
    ]
    markdown = [m.value for m in at.markdown]
    assert r"Overview \*text\*" in markdown  # LLM text is escaped
    assert any("`asyncio`" in m for m in markdown)  # inline code stays code
    assert any("**To become a better fit**" in m for m in markdown)


def test_limit_panel_with_access_code(llm, monkeypatch):
    monkeypatch.setenv("ACCESS_CODE", "Open Sesame")
    st.cache_resource.clear()  # a fresh usage store for this test
    refused = BudgetExceededError("usage.limit_reached", offer_access_code=True, limit="0.10")
    llm.side_effect = refused
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    _start(at)
    assert _state(at).stage == Stage.START
    assert any(s.value == "Daily AI limit reached" for s in at.subheader)
    panel = " ".join(m.value for m in at.markdown)
    assert "You've used today's free AI budget ($0.10)" in panel and "kostiantyn@lozhkin.dev" in panel
    assert "Open Sesame" not in panel

    at.text_input(key="access_code_input").input("wrong").run()
    assert any("Attempts left today: 4" in w.value for w in at.warning)
    assert at.text_input(key="access_code_input").value == ""  # the code isn't kept

    at.text_input(key="access_code_input").input("  open sesame ").run()
    assert any("your daily limit is now $1.00" in s.value for s in at.success)
    assert not any(s.value == "Daily AI limit reached" for s in at.subheader)
    assert _state(at).error is None

    llm.side_effect = _reply
    at.button(key="start_btn").click().run()
    if _state(at).stage == Stage.LOADING:
        at.run()
    assert _state(at).stage == Stage.QUESTION
    st.cache_resource.clear()
