import pytest

from interview.controllers import AppState, InterviewController, Stage
from interview.errors import CvAnalysisError, CvMatchError, PageUnavailableError, SummaryError
from interview.i18n import Message
from interview.models import AnswerLength, InterviewSettings, Language, LlmModel, Position, QuestionCategory
from interview.services import OpenRouterConnector, QuestionGenerator
from tests.conftest import (
    FakeConnector,
    FakeCvAnalyzer,
    FakeCvMatcher,
    FakeDetector,
    FakeEvaluator,
    FakeGenerator,
    FakeSummarizer,
)


@pytest.fixture
def generator():
    return FakeGenerator()


@pytest.fixture
def detector():
    return FakeDetector()


@pytest.fixture
def cv_analyzer():
    return FakeCvAnalyzer()


@pytest.fixture
def evaluator():
    return FakeEvaluator()


@pytest.fixture
def cv_matcher():
    return FakeCvMatcher()


@pytest.fixture
def summarizer():
    return FakeSummarizer()


@pytest.fixture
def controller(generator, detector, cv_analyzer, evaluator, cv_matcher, summarizer):
    controller = InterviewController(
        {},
        generator=generator,
        detector=detector,
        cv_analyzer=cv_analyzer,
        evaluator=evaluator,
        cv_matcher=cv_matcher,
        summarizer=summarizer,
    )
    # 3 questions without a CV (2 hard + 1 soft), 5 with one
    _set(controller, 2, 2, 1, AnswerLength.STANDARD)
    return controller


def _set(controller, cv, hard, soft, length, code_review=0):
    controller.update_settings(
        cv_questions=cv,
        hard_questions=hard,
        code_review_questions=code_review,
        soft_questions=soft,
        answer_length=length,
    )


def _settings(cv, hard, soft, length, code_review=0):
    return InterviewSettings(
        cv_questions=cv,
        hard_questions=hard,
        code_review_questions=code_review,
        soft_questions=soft,
        answer_length=length,
    )


def _start_interview(controller, name="Python Developer"):
    assert controller.start(name) is False
    controller.load_questions()
    assert controller.state.stage == Stage.QUESTION


# ---------- state ----------


def test_initial_state_is_stored_in_store():
    store = {}
    controller = InterviewController(store, generator=FakeGenerator(), detector=FakeDetector())
    assert isinstance(store["app_state"], AppState)
    assert controller.state.stage == Stage.START
    assert controller.state.language == Language.ENGLISH


def test_existing_state_is_reused():
    state = AppState(stage=Stage.RESULTS)
    controller = InterviewController({"app_state": state}, generator=FakeGenerator(), detector=FakeDetector())
    assert controller.state is state


def test_question_count_comes_from_generator(controller):
    assert controller.question_count == 3


def test_t_uses_app_language(controller):
    assert controller.t("question.next") == "Next"
    controller.set_language(Language.GERMAN)
    assert controller.t("question.next") != "Next"


# ---------- start ----------


def test_start_with_name_goes_to_loading(controller):
    assert controller.start("  Python Developer ") is False
    assert controller.state.stage == Stage.LOADING
    assert controller.state.position.title == "Python Developer"


def test_start_without_name_asks_for_confirmation(controller):
    assert controller.start("   ") is True
    assert controller.state.stage == Stage.START
    controller.confirm_general_interview()
    assert controller.state.stage == Stage.LOADING


def test_start_clears_previous_error(controller):
    controller.state.error = Message("start.load_failed", {"detail": "x"})
    controller.start("Dev")
    assert controller.state.error is None


def test_detected_position_takes_precedence_over_typed_name(controller):
    controller.submit_job_url("https://example.com/job")
    controller.detect_position()
    controller.start("Something typed")
    assert controller.state.position.name == "Backend Developer"
    assert controller.state.position.source_url == "https://example.com/job"


def test_start_with_typed_description(controller):
    long_text = "x" * (Position.MAX_DESCRIPTION_LENGTH + 10)
    controller.start("Dev", "  " + long_text)
    assert controller.state.position.description == "x" * Position.MAX_DESCRIPTION_LENGTH
    controller.start("Dev", "   ")
    assert controller.state.position.description is None


def test_detected_position_ignores_typed_description(controller):
    controller.submit_job_url("https://example.com/job")
    controller.detect_position()
    controller.start("Something typed", "Typed description")
    assert controller.state.position.description is None


# ---------- loading ----------


def test_load_questions_success(controller, generator):
    controller.start("Dev")
    controller.state.language = Language.UKRAINIAN  # whatever is current is passed on
    controller.load_questions()
    assert controller.state.stage == Stage.QUESTION
    assert controller.state.interviewer.count == 3
    assert generator.calls == [(controller.state.position, Language.UKRAINIAN, None, controller.state.settings)]


def test_load_questions_failure_returns_to_start_with_error():
    controller = InterviewController(
        {}, generator=FakeGenerator(error=RuntimeError("API down")), detector=FakeDetector()
    )
    controller.start("Dev")
    controller.load_questions()
    assert controller.state.stage == Stage.START
    assert controller.state.error == Message("start.load_failed", {"detail": "API down"})
    assert controller.state.interviewer is None


# ---------- questions ----------


def test_go_next_with_empty_answer_sets_notice_and_stays(controller):
    _start_interview(controller)
    controller.go_next("   ")
    assert controller.state.interviewer.index == 0
    assert controller.pop_notice() == Message("question.empty_answer")
    assert controller.pop_notice() is None  # notice is one-off


def test_go_next_saves_answer_and_advances(controller):
    _start_interview(controller)
    controller.go_next("  my answer ")
    interviewer = controller.state.interviewer
    assert interviewer.index == 1
    assert interviewer.questions[0].answer == "my answer"


def test_go_back_saves_answer_without_validation(controller):
    _start_interview(controller)
    controller.go_next("first")
    controller.go_back("")  # empty is fine when going back
    interviewer = controller.state.interviewer
    assert interviewer.index == 0
    assert interviewer.questions[1].answer == ""
    assert controller.pop_notice() is None


def test_answering_last_question_goes_to_evaluation(controller, evaluator):
    _start_interview(controller)
    for answer in ("a", "b", "c"):
        controller.go_next(answer)
    state = controller.state
    assert state.stage == Stage.EVALUATING
    assert state.result is None and evaluator.calls == []  # the slow part runs in evaluate_answers()

    controller.evaluate_answers()
    assert state.stage == Stage.RESULTS
    assert len(state.result.evaluations) == 3
    assert [e.question.answer for e in state.result.evaluations] == ["a", "b", "c"]
    assert state.result.total == 21 and state.result.max_total == 30


def test_evaluation_gets_app_language_position_and_profile(controller, evaluator):
    controller.set_language(Language.GERMAN)
    controller.set_cv_consent(True)
    controller.submit_cv("cv.pdf", b"%PDF")
    controller.analyze_cv()
    _start_interview(controller)
    for i in range(controller.state.interviewer.count):
        controller.go_next(f"answer {i}")
    controller.evaluate_answers()
    questions, position, language, profile, answer_length = evaluator.calls[0]
    assert language is Language.GERMAN and answer_length is AnswerLength.STANDARD
    assert position.name == "Python Developer"
    assert profile is controller.state.candidate_profile
    # CV questions come first and are marked, so they are judged as experience questions
    assert [q.about_cv for q in questions] == [True, True, False, False, False]
    assert questions[-1].category is QuestionCategory.SOFT


def test_restart_resets_state_but_keeps_language_and_settings(controller):
    controller.set_language(Language.RUSSIAN)
    settings = controller.state.settings
    _start_interview(controller)
    controller.restart()
    assert controller.state.stage == Stage.START
    assert controller.state.interviewer is None
    assert controller.state.language == Language.RUSSIAN
    assert controller.state.settings == settings


# ---------- summary ----------


def _answer_all(controller, answer="An answer"):
    _start_interview(controller)
    while controller.state.stage == Stage.QUESTION:
        controller.go_next(answer)
    controller.evaluate_answers()


def test_summary_is_written_after_the_evaluation(controller, summarizer):
    controller.set_language(Language.GERMAN)
    _answer_all(controller)
    state = controller.state
    assert state.stage == Stage.RESULTS and state.summary_pending and summarizer.calls == []  # slow: the view runs it

    controller.summarize()
    assert not state.summary_pending
    assert state.summary.overview == "Overview in German"
    result, position, language, profile, answer_length = summarizer.calls[0]
    assert result is state.result and position.name == "Python Developer"
    assert language == Language.GERMAN and profile is None and answer_length == AnswerLength.STANDARD


def test_summary_gets_the_cv_profile(controller, summarizer):
    controller.set_cv_consent(True)
    controller.submit_cv("cv.pdf", b"%PDF")
    controller.analyze_cv()
    _answer_all(controller)
    controller.summarize()
    assert summarizer.calls[0][3] is controller.state.candidate_profile


def test_no_summary_for_test_answers_only(controller, summarizer):
    _answer_all(controller, answer="test")
    assert not controller.state.summary_pending


def test_failed_summary_keeps_scores_and_can_be_retried(controller, summarizer):
    summarizer.error = SummaryError("error.summary_failed", detail="API down")
    _answer_all(controller)
    controller.summarize()
    state = controller.state
    assert state.summary is None and state.summary_error == Message("error.summary_failed", {"detail": "API down"})
    assert state.result.total > 0

    summarizer.error = None
    controller.retry_summary()
    assert state.summary_error is None and state.summary_pending
    controller.summarize()
    assert state.summary is not None


def test_restart_drops_the_summary(controller):
    _answer_all(controller)
    controller.summarize()
    controller.restart()
    assert controller.state.summary is None and not controller.state.summary_pending


# ---------- LLM model ----------


def test_default_model():
    assert InterviewController({}, generator=FakeGenerator()).state.model == LlmModel.default()


def test_model_goes_to_every_connector():
    controller = InterviewController({})  # real services, each with its own (lazy, keyless) connector
    controller.set_model(LlmModel.MISTRAL)
    services = (controller.generator, controller.evaluator, controller.detector, controller.cv_analyzer)
    services += (controller.cv_matcher, controller.summarizer)
    assert {s.connector.model for s in services} == {LlmModel.MISTRAL.value}
    # A new controller on the same store (the next Streamlit run) points its services at the stored model
    assert InterviewController(controller._store).generator.connector.model == LlmModel.MISTRAL.value


def test_model_reaches_an_injected_connector():
    connector = FakeConnector()
    InterviewController({"app_state": AppState(model=LlmModel.CLAUDE)}, generator=QuestionGenerator(connector))
    assert connector.model == LlmModel.CLAUDE.value


def test_model_can_change_only_on_start_page(controller):
    controller.set_model(LlmModel.CLAUDE)
    _start_interview(controller)
    controller.set_model(LlmModel.MISTRAL)
    assert controller.state.model == LlmModel.CLAUDE


def test_restart_keeps_model(controller):
    controller.set_model(LlmModel.MISTRAL)
    _start_interview(controller)
    controller.restart()
    assert controller.state.model == LlmModel.MISTRAL


def test_connector_default_model_is_the_default_choice():
    assert OpenRouterConnector(api_key="k").model == LlmModel.default().value


# ---------- settings ----------


def test_default_settings():
    controller = InterviewController({}, generator=FakeGenerator(), detector=FakeDetector())
    assert controller.state.settings == _settings(2, 7, 3, AnswerLength.STANDARD)
    assert controller.question_count == 10  # no CV: its questions aren't counted


def test_update_settings_clamps_counts(controller):
    _set(controller, -1, 25, 4, "detailed")
    assert controller.state.settings == _settings(0, 20, 4, AnswerLength.DETAILED)
    assert controller.question_count == 24


def test_settings_are_passed_to_generator_and_evaluator(controller, generator, evaluator):
    _set(controller, 2, 1, 3, AnswerLength.SHORT)
    _start_interview(controller)
    assert generator.calls[0][3] == _settings(2, 1, 3, AnswerLength.SHORT)
    questions = controller.state.interviewer.questions
    assert [q.category for q in questions] == [QuestionCategory.HARD] + [QuestionCategory.SOFT] * 3
    for i in range(len(questions)):
        controller.go_next(f"answer {i}")
    controller.evaluate_answers()
    assert evaluator.calls[0][4] is AnswerLength.SHORT


def test_settings_only_change_on_start_page(controller):
    _start_interview(controller)
    _set(controller, 1, 1, 1, AnswerLength.SHORT)
    assert controller.state.settings == _settings(2, 2, 1, AnswerLength.STANDARD)


def test_code_review_questions_are_part_of_hard_skills(controller, generator):
    _set(controller, 0, 3, 1, AnswerLength.STANDARD, code_review=2)
    assert controller.question_count == 4  # code reviews don't add questions
    _start_interview(controller)
    questions = controller.state.interviewer.questions
    assert [q.category for q in questions] == [
        QuestionCategory.HARD,
        QuestionCategory.CODE_REVIEW,
        QuestionCategory.CODE_REVIEW,
        QuestionCategory.SOFT,
    ]
    assert questions[1].snippet.code == "x = 1"


def test_fewer_hard_skill_questions_lower_code_review(controller):
    _set(controller, 0, 5, 0, AnswerLength.STANDARD, code_review=4)
    _set(controller, 0, 2, 0, AnswerLength.STANDARD, code_review=4)
    assert controller.state.settings.code_review_questions == 2
    _set(controller, 0, 0, 1, AnswerLength.STANDARD, code_review=4)
    assert controller.state.settings.code_review_questions == 0


def test_super_easy_interview_is_answered_by_choosing(controller):
    _set(controller, 0, 1, 1, AnswerLength.SUPER_EASY)
    _start_interview(controller)
    controller.go_next([])  # nothing chosen
    assert controller.pop_notice() == Message("question.no_option")
    controller.go_next([0])
    controller.go_back(None)  # back to question 1, nothing chosen on question 2
    questions = controller.state.interviewer.questions
    assert questions[0].answer == [0] and questions[1].answer == []
    controller.go_next([1])
    controller.go_next([2])
    assert controller.state.stage == Stage.EVALUATING
    assert [q.answer for q in questions] == [[1], [2]]


def test_start_without_questions_stays_with_error(controller, generator):
    _set(controller, 5, 0, 0, AnswerLength.STANDARD)  # CV questions, but no CV
    assert controller.start("Dev") is False
    assert controller.state.stage == Stage.START
    assert controller.state.error == Message("start.no_questions")


# ---------- job link ----------


def test_submit_job_url_marks_detection_pending(controller):
    controller.submit_job_url("  https://example.com/job ")
    state = controller.state
    assert state.job_url == "https://example.com/job"
    assert state.detection_pending is True
    assert state.detected_position is None and state.url_error is None


def test_submit_empty_job_url_does_nothing(controller):
    controller.submit_job_url("  ")
    assert controller.state.detection_pending is False
    assert controller.state.url_error is None


def test_fetch_empty_job_url_reports_error(controller):
    controller.fetch_job_url("")
    assert controller.state.url_error == Message("error.url_empty")
    assert controller.state.detection_pending is False


def test_detect_position_success(controller, detector):
    controller.submit_job_url("https://example.com/job")
    controller.detect_position()
    state = controller.state
    assert state.detection_pending is False
    assert state.detected_title == "Backend Developer"
    assert detector.calls == [("https://example.com/job", Language.ENGLISH)]


def test_detect_position_failure_sets_url_error():
    error = PageUnavailableError("error.import_unavailable", detail="http_404")
    controller = InterviewController({}, generator=FakeGenerator(), detector=FakeDetector(error=error))
    controller.submit_job_url("https://example.com/job")
    controller.detect_position()
    assert controller.state.url_error == error.message
    assert controller.state.detected_position is None
    assert controller.state.detection_pending is False


def test_clear_job_url(controller):
    controller.submit_job_url("https://example.com/job")
    controller.detect_position()
    controller.clear_job_url()
    state = controller.state
    assert state.job_url == "" and state.detected_position is None
    assert state.url_error is None and state.detection_pending is False


# ---------- language ----------


def test_language_can_change_only_on_start_page(controller):
    assert controller.can_change_language
    controller.start("Dev")
    assert not controller.can_change_language
    controller.set_language(Language.GERMAN)
    assert controller.state.language == Language.ENGLISH


def test_set_language_accepts_value(controller):
    controller.set_language("German")
    assert controller.state.language is Language.GERMAN


def test_set_same_language_is_noop(controller):
    controller.submit_job_url("https://example.com/job")
    controller.detect_position()
    controller.set_language(Language.ENGLISH)
    assert controller.state.detected_position is not None
    assert controller.state.detection_pending is False


def test_language_change_redetects_position(controller, detector):
    controller.submit_job_url("https://example.com/job")
    controller.detect_position()
    controller.set_language(Language.GERMAN)
    assert controller.state.detected_position is None
    assert controller.state.detection_pending is True
    assert controller.state.job_url == "https://example.com/job"
    controller.detect_position()
    assert detector.calls[-1] == ("https://example.com/job", Language.GERMAN)
    assert controller.state.detected_position.language is Language.GERMAN


def test_language_change_keeps_manual_title(controller):
    controller.state.position = Position(name="Typed by hand")
    controller.set_language(Language.UKRAINIAN)
    assert controller.state.detection_pending is False


# ---------- CV ----------


def _upload_cv(controller, data=b"%PDF-cv"):
    controller.set_cv_consent(True)
    controller.submit_cv("cv.pdf", data)
    assert controller.state.cv_pending is True
    controller.analyze_cv()


def test_submit_cv_marks_analysis_pending(controller):
    controller.set_cv_consent(True)
    controller.submit_cv("cv.pdf", b"%PDF-cv")
    state = controller.state
    assert (state.cv_name, state.cv_data, state.cv_pending) == ("cv.pdf", b"%PDF-cv", True)
    assert state.candidate_profile is None and state.cv_error is None


def test_submit_cv_without_data_clears_it(controller):
    _upload_cv(controller)
    controller.submit_cv("", None)  # the user removed the file from the uploader
    state = controller.state
    assert state.candidate_profile is None and state.cv_data is None and not state.cv_pending


def test_analyze_cv_success_adds_cv_questions_to_count(controller, cv_analyzer):
    _upload_cv(controller)
    assert controller.state.cv_pending is False
    assert controller.state.candidate_profile is not None
    assert cv_analyzer.calls == [(b"%PDF-cv", Language.ENGLISH)]
    assert controller.question_count == 3 + 2


def test_analyze_cv_failure_sets_cv_error():
    error = CvAnalysisError("error.cv_no_text")
    controller = InterviewController(
        {}, generator=FakeGenerator(), detector=FakeDetector(), cv_analyzer=FakeCvAnalyzer(error=error)
    )
    _upload_cv(controller)
    assert controller.state.cv_error == error.message
    assert controller.state.candidate_profile is None and not controller.state.cv_pending


def test_clear_cv(controller):
    _upload_cv(controller)
    controller.clear_cv()
    state = controller.state
    assert state.cv_name == "" and state.cv_data is None and state.candidate_profile is None
    assert controller.question_count == 3


def test_cv_questions_come_first_and_profile_goes_to_generator(controller, generator):
    _upload_cv(controller)
    _start_interview(controller)
    texts = [q.text for q in controller.state.interviewer.questions]
    assert texts == ["CV question 1?", "CV question 2?", "Question 1?", "Question 2?", "Question 3?"]
    assert generator.calls[0][2] is controller.state.candidate_profile


def test_language_change_reanalyzes_cv(controller, cv_analyzer):
    _upload_cv(controller)
    controller.set_language(Language.GERMAN)
    assert controller.state.candidate_profile is None and controller.state.cv_pending is True
    controller.analyze_cv()
    assert cv_analyzer.calls[-1] == (b"%PDF-cv", Language.GERMAN)
    assert controller.state.candidate_profile.language is Language.GERMAN


def test_restart_drops_cv(controller):
    _upload_cv(controller)
    controller.restart()
    assert controller.state.candidate_profile is None and controller.state.cv_data is None


# ---------- CV match ----------


def _with_cv(controller):
    controller.set_cv_consent(True)
    controller.submit_cv("cv.pdf", b"%PDF")
    controller.analyze_cv()


def test_no_cv_match_without_cv_or_title(controller, cv_matcher):
    assert not controller.needs_cv_match("Python Developer")  # no CV
    _with_cv(controller)
    assert controller.match_target("  ") is None
    assert not controller.needs_cv_match("")
    controller.match_cv("")
    assert cv_matcher.calls == [] and controller.current_cv_match("") is None


def test_typed_title_gives_approximate_match_once(controller, cv_matcher):
    _with_cv(controller)
    assert controller.needs_cv_match("Python Developer")
    controller.match_cv("Python Developer")
    match = controller.current_cv_match("Python Developer")
    assert match.score == 70 and match.approximate
    assert not controller.needs_cv_match("Python Developer")  # cached for the same title
    assert controller.current_cv_match("Java Developer") is None  # stale for another title
    assert controller.needs_cv_match("Java Developer")
    profile, position, language = cv_matcher.calls[0]
    assert profile is controller.state.candidate_profile and position.name == "Python Developer"


def test_typed_description_gives_precise_match_per_text(controller, cv_matcher):
    _with_cv(controller)
    controller.match_cv("Dev", "Django, PostgreSQL, 5+ years")
    match = controller.current_cv_match("Dev", "Django, PostgreSQL, 5+ years")
    assert match and not match.approximate
    assert cv_matcher.calls[0][1].description == "Django, PostgreSQL, 5+ years"
    assert controller.needs_cv_match("Dev", "Flask")  # another description: compared again
    assert controller.match_target("", "Django") is None  # a description alone has no title to compare to


def test_detected_position_gives_precise_match(controller, detector):
    detector.position = Position(name="Backend Developer", tech_stack=["Python"])
    controller.submit_job_url("https://example.com/job")
    controller.detect_position()
    _with_cv(controller)
    controller.match_cv("ignored typed title")
    match = controller.current_cv_match("")
    assert match and not match.approximate


def test_cv_match_is_reset_by_new_cv_and_language(controller, cv_matcher):
    _with_cv(controller)
    controller.match_cv("Dev")
    controller.set_language(Language.GERMAN)  # re-analyses the CV
    assert controller.state.cv_match is None and controller.state.cv_pending
    controller.analyze_cv()
    assert controller.needs_cv_match("Dev")
    controller.clear_cv()
    assert controller.state.cv_match_for is None and not controller.needs_cv_match("Dev")


def test_cv_match_error_is_remembered(controller, cv_matcher):
    cv_matcher.error = CvMatchError("error.cv_match_failed", detail="down")
    _with_cv(controller)
    controller.match_cv("Dev")
    assert controller.current_cv_match("Dev") is None
    assert controller.current_cv_match_error("Dev") == Message("error.cv_match_failed", {"detail": "down"})
    assert not controller.needs_cv_match("Dev")  # not retried on every rerun


def test_failed_cv_match_can_recover_for_changed_position(controller, cv_matcher):
    _with_cv(controller)
    cv_matcher.error = CvMatchError("error.cv_match_failed", detail="temporary outage")
    controller.match_cv("Dev", "Python")
    assert controller.current_cv_match_error("Dev", "Python") is not None
    assert controller.current_cv_match_error("Dev", "Java") is None
    assert controller.needs_cv_match("Dev", "Java")

    cv_matcher.error = None
    controller.match_cv("Dev", "Java")

    assert controller.current_cv_match("Dev", "Java").score == 70
    assert controller.current_cv_match_error("Dev", "Java") is None
    assert controller.current_cv_match("Dev", "Python") is None
    assert len(cv_matcher.calls) == 2


def test_replacing_cv_invalidates_match_even_with_same_filename(controller, cv_matcher):
    _with_cv(controller)
    controller.match_cv("Dev")
    old_profile = controller.state.candidate_profile

    controller.set_cv_consent(True)
    controller.submit_cv("cv.pdf", b"replacement PDF")

    assert controller.current_cv_match("Dev") is None
    assert controller.current_cv_match_error("Dev") is None
    assert not controller.needs_cv_match("Dev")  # analysis must finish first
    controller.analyze_cv()
    assert controller.state.candidate_profile is not old_profile
    assert controller.needs_cv_match("Dev")
    controller.match_cv("Dev")
    assert cv_matcher.calls[-1][0] is controller.state.candidate_profile
    assert len(cv_matcher.calls) == 2


def test_result_pdf_only_on_the_results_page(generator, evaluator):
    from interview.models import Evaluation, InterviewResult, QuestionText

    controller = InterviewController({}, generator=generator, evaluator=evaluator)
    assert controller.result_pdf() is None

    controller.state.result = InterviewResult([Evaluation(QuestionText("Question?"), 8, "Good.")])
    controller.state.stage = Stage.RESULTS
    assert controller.result_pdf().startswith(b"%PDF")


# ---------- CV consent ----------


def test_a_real_cv_is_refused_without_consent(controller, cv_analyzer):
    controller.submit_cv("cv.pdf", b"%PDF-cv")
    assert controller.state.cv_data is None and not controller.state.cv_pending
    controller.state.cv_name, controller.state.cv_data, controller.state.cv_pending = "cv.pdf", b"%PDF-cv", True
    controller.analyze_cv()  # e.g. state left over from before the consent was withdrawn: still not sent
    assert cv_analyzer.calls == []
    assert controller.state.cv_data is None and controller.state.candidate_profile is None


def test_the_demo_cv_needs_no_consent(controller, cv_analyzer):
    controller.use_demo_cv()
    controller.analyze_cv()
    assert controller.state.cv_demo and controller.state.candidate_profile is not None
    assert len(cv_analyzer.calls) == 1


def test_withdrawing_consent_drops_the_cv_profile_and_match(controller):
    _with_cv(controller)
    controller.match_cv("Backend Developer")
    assert controller.current_cv_match("Backend Developer") is not None
    controller.set_cv_consent(False)
    state = controller.state
    assert (state.cv_name, state.cv_data, state.candidate_profile, state.cv_match) == ("", None, None, None)
    assert not controller.needs_cv_match("Backend Developer")


def test_withdrawing_consent_keeps_the_demo_cv(controller):
    controller.use_demo_cv()
    controller.analyze_cv()
    controller.set_cv_consent(False)
    assert controller.state.cv_demo and controller.state.candidate_profile is not None
