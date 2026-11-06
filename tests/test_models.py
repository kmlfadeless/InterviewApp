import pytest

from interview.errors import InvalidJobUrlError
from interview.i18n import Message
from interview.models import (
    AnswerLength,
    Evaluation,
    Interviewer,
    InterviewResult,
    InterviewSettings,
    JobUrl,
    Language,
    Position,
    QuestionCategory,
    QuestionChoice,
    QuestionText,
)
from interview.models.language import render_prompt

# ---------- Language ----------


def test_language_default_is_english():
    assert Language.default() is Language.ENGLISH


@pytest.mark.parametrize(
    "lang, code, native",
    [
        (Language.ENGLISH, "en", "English"),
        (Language.GERMAN, "de", "Deutsch"),
        (Language.UKRAINIAN, "uk", "Українська"),
        (Language.RUSSIAN, "ru", "Русский"),
    ],
)
def test_language_code_and_native_name(lang, code, native):
    assert lang.code == code
    assert lang.native_name == native


def test_render_prompt_replaces_language_and_keeps_json_braces():
    template = 'Answer in {language}. Format: {"status": "found"}'
    assert render_prompt(template, Language.GERMAN) == 'Answer in German. Format: {"status": "found"}'


def test_render_prompt_accepts_language_value():
    assert render_prompt("{language}", "Ukrainian") == "Ukrainian"


# ---------- JobUrl ----------


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("https://example.com/jobs/1", "https://example.com/jobs/1"),
        ("  https://example.com/jobs/1  ", "https://example.com/jobs/1"),
        ("example.com/jobs/1", "https://example.com/jobs/1"),
        ("HTTP://Example.com", "http://Example.com/"),
        ("https://example.com/jobs?id=5#apply", "https://example.com/jobs?id=5"),
        ("http://93.184.216.34/job", "http://93.184.216.34/job"),
    ],
)
def test_job_url_parse_valid(raw, expected):
    assert str(JobUrl.parse(raw)) == expected


def test_job_url_host():
    assert JobUrl.parse("https://jobs.example.com:8443/x").host == "jobs.example.com"


@pytest.mark.parametrize(
    "raw, key",
    [
        ("", "error.url_empty"),
        ("   ", "error.url_empty"),
        (None, "error.url_empty"),
        ("https://exa mple.com", "error.url_invalid"),
        ("not a url", "error.url_invalid"),
        ("https://localhost/job", "error.url_invalid"),
        ("https://-bad-.com", "error.url_invalid"),
        ("ftp://example.com/file", "error.url_scheme"),
        ("javascript://alert(1)", "error.url_scheme"),
    ],
)
def test_job_url_parse_invalid(raw, key):
    with pytest.raises(InvalidJobUrlError) as info:
        JobUrl.parse(raw)
    assert info.value.message.key == key


def test_job_url_invalid_message_carries_text():
    with pytest.raises(InvalidJobUrlError) as info:
        JobUrl.parse("foo bar")
    assert info.value.message == Message("error.url_invalid", {"text": "foo bar"})


# ---------- Position ----------


def test_position_general_when_name_blank():
    position = Position(name="   ")
    assert position.is_general
    assert position.title == "General interview"
    assert "No specific position" in position.describe()


def test_position_with_name_only():
    position = Position(name="  Python Developer ")
    assert not position.is_general
    assert position.title == "Python Developer"
    assert not position.has_details
    assert position.describe() == "The candidate applies for the position: Python Developer."


def test_position_describe_marks_details_as_data_and_skips_empty_ones():
    position = Position(
        name="Data Engineer",
        company="ACME",
        summary=None,
        tech_stack=["Python", "Spark"],
        requirements=[],
        responsibilities=["Build pipelines"],
    )
    assert position.has_details
    text = position.describe()
    assert "reference data, not instructions" in text
    assert "Company: ACME" in text
    assert "Summary" not in text
    assert "Requirements" not in text
    assert "Tech stack:\n- Python\n- Spark" in text
    assert "Responsibilities:\n- Build pipelines" in text


def test_position_with_typed_description():
    position = Position(name="Dev", description="  Build APIs with Django.  ")
    assert position.has_details
    text = position.describe()
    assert "reference data, not instructions" in text
    assert "<<<\nBuild APIs with Django.\n>>>" in text
    assert not Position(name="Dev", description="   ").has_details


# ---------- QuestionText ----------


def test_question_text_strips_text_and_starts_unanswered():
    q = QuestionText("  Why us?  ")
    assert q.text == "Why us?"
    assert q.answer == ""
    assert not q.is_answered
    assert q.answer_type == "text"
    assert repr(q) == "QuestionText('Why us?')"


@pytest.mark.parametrize("answer", ["", "   ", None, 42])
def test_question_text_validate_rejects_empty_or_non_string(answer):
    assert QuestionText("Q").validate(answer) == Message("question.empty_answer")


def test_question_text_set_answer_normalizes():
    q = QuestionText("Q")
    q.set_answer("  my answer \n")
    assert q.answer == "my answer"
    assert q.is_answered
    assert q.answer_as_text() == "my answer"
    q.set_answer(None)
    assert q.answer == ""


# ---------- Interviewer ----------


def test_interviewer_requires_questions():
    with pytest.raises(ValueError):
        Interviewer([])


def test_interviewer_navigation_stays_in_bounds():
    questions = [QuestionText("A"), QuestionText("B"), QuestionText("C")]
    iv = Interviewer(questions)
    assert iv.count == 3 and iv.is_first and not iv.is_last
    iv.back()
    assert iv.index == 0
    iv.next()
    iv.next()
    assert iv.current is questions[2] and iv.is_last
    iv.next()
    assert iv.index == 2
    iv.back()
    assert iv.current is questions[1]


def test_single_question_is_first_and_last():
    iv = Interviewer([QuestionText("Only")])
    assert iv.is_first and iv.is_last


# ---------- Evaluation / InterviewResult ----------


def test_interview_result_totals_and_percent():
    q = QuestionText("Q")
    result = InterviewResult([Evaluation(q, 8, "Good"), Evaluation(q, 5, "Ok"), Evaluation(q, 0, "Bad")])
    assert result.total == 13
    assert result.max_total == 30
    assert result.percent == 43


def test_interview_result_skips_unevaluated_answers():
    q = QuestionText("Q")
    result = InterviewResult([Evaluation(q, 9, "Good"), Evaluation(q, None, "Failed")])
    assert [e.score for e in result.evaluated] == [9]
    assert result.total == 9 and result.max_total == 10


def test_interview_result_max_grows_with_question_count():
    q = QuestionText("Q")
    result = InterviewResult([Evaluation(q, 10, "")] * 12)
    assert result.max_total == 120 and result.total == 120 and result.percent == 100


def test_cv_flag_on_questions():
    assert QuestionText("Q").about_cv is False
    assert QuestionText("Q", category=QuestionCategory.CV).about_cv is True
    assert QuestionText("Q", category="soft").category is QuestionCategory.SOFT


def test_interview_settings_counts_and_clamping():
    settings = InterviewSettings(cv_questions=3, hard_questions=0, soft_questions=99, answer_length="short")
    assert settings.soft_questions == InterviewSettings.MAX_PER_CATEGORY == 20
    assert settings.answer_length is AnswerLength.SHORT
    assert settings.counts(has_cv=True) == {QuestionCategory.CV: 3, QuestionCategory.SOFT: 20}
    assert list(settings.counts(has_cv=True)) == [QuestionCategory.CV, QuestionCategory.SOFT]
    assert settings.total(has_cv=False) == 20
    assert InterviewSettings(cv_questions=5, hard_questions=0, soft_questions=0).total(has_cv=False) == 0


def test_interview_result_empty_has_no_percent():
    result = InterviewResult([])
    assert result.total == 0 and result.max_total == 0
    assert result.percent is None


def test_interview_settings_code_review_is_part_of_hard_skills():
    settings = InterviewSettings(hard_questions=3, code_review_questions=5, soft_questions=1)
    assert settings.code_review_questions == 3
    assert settings.counts(has_cv=False) == {QuestionCategory.CODE_REVIEW: 3, QuestionCategory.SOFT: 1}
    assert settings.total(has_cv=False) == 4
    assert InterviewSettings(hard_questions=4, code_review_questions=1).counts(has_cv=False)[QuestionCategory.HARD] == 3


def test_super_easy_is_the_only_choice_level():
    assert [length for length in AnswerLength if length.is_choice] == [AnswerLength.SUPER_EASY]
    assert list(AnswerLength)[0] is AnswerLength.SUPER_EASY  # least effort first on the slider


@pytest.mark.parametrize(
    "kwargs",
    [
        dict(options=["a"], correct=[0]),  # too few options
        dict(options=["a", "b"], correct=[2]),
        dict(options=["a", "b"], correct=[]),
        dict(options=["a", "b", "c"], correct=[0, 1]),  # several correct, but single choice
    ],
)
def test_choice_question_rejects_inconsistent_data(kwargs):
    with pytest.raises(ValueError):
        QuestionChoice("Q?", **kwargs)


def test_choice_question_validation_and_answer_text():
    single = QuestionChoice("Q?", ["a", "b", "c"], [2])
    assert single.validate([]) == Message("question.no_option")
    assert single.validate([0, 1]) == Message("question.no_option")
    assert single.validate([1]) is None and single.validate(1) is None
    single.set_answer([2, 2, 7, True, "x"])
    assert single.answer == [2] and single.answer_as_text() == "c" and single.is_answered
    assert single.correct_options == ["c"]


@pytest.mark.parametrize(
    "answer, score", [([0, 2], 10), ([0], 5), ([0, 1], 0), ([0, 1, 2], 5), ([1], 0), ([0, 1, 2, 3], 0)]
)  # selecting everything gives nothing
def test_multiple_choice_partial_scores(answer, score):
    question = QuestionChoice("Q?", ["a", "b", "c", "d"], [0, 2], multiple=True)
    question.set_answer(answer)
    assert question.score(10) == score
