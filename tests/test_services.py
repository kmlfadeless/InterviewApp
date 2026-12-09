import json
import socket
from types import SimpleNamespace

import httpx
import pytest

from interview.errors import (
    AmbiguousPositionError,
    CvAnalysisError,
    CvMatchError,
    InvalidJobUrlError,
    PageUnavailableError,
    PositionDetectionError,
    PositionNotFoundError,
    SummaryError,
)
from interview.i18n import Message, translate
from interview.models import (
    Advice,
    AnswerLength,
    CandidateProfile,
    CodeSnippet,
    Evaluation,
    InterviewResult,
    InterviewSettings,
    JobUrl,
    Language,
    Mistake,
    Position,
    QuestionCategory,
    QuestionChoice,
    QuestionText,
    Skill,
)
from interview.services import (
    AnswerEvaluator,
    CvAnalyzer,
    CvMatcher,
    InterviewSummarizer,
    OpenRouterConnector,
    PositionDetector,
    QuestionGenerator,
    WebPage,
    WebPageFetcher,
    pdf_text,
)
from interview.services import web_page_fetcher as fetcher_module
from interview.services.pdf_text import extract_pdf_text
from interview.services.web_page_fetcher import _job_posting_titles
from tests.conftest import FakeConnector, make_pdf

# ---------- OpenRouterConnector ----------


def test_connector_without_key_fails_lazily():
    connector = OpenRouterConnector(api_key=None)  # constructing must not fail
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        connector.complete("system", "user")


def test_connector_complete_sends_system_and_user_messages():
    captured = {}

    def create(**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="hello"))])

    connector = OpenRouterConnector(model="some/model", api_key="test-key")
    connector._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))

    assert connector.complete("sys", "usr", temperature=0) == "hello"
    assert captured["model"] == "some/model"
    assert captured["temperature"] == 0
    assert captured["messages"] == [{"role": "system", "content": "sys"}, {"role": "user", "content": "usr"}]


def test_connector_returns_empty_string_for_missing_content():
    connector = OpenRouterConnector(api_key="test-key")
    reply = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=None))])
    connector._client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **_: reply)))
    assert connector.complete("s", "u") == ""


# ---------- AnswerEvaluator ----------

EVAL_REPLY = json.dumps(
    {
        "score": 4,
        "explanation": "You described lists, not tuples.",
        "mistakes": [{"wrong": "Tuples are mutable", "correct": "Tuples are immutable"}, {"wrong": "", "correct": "x"}],
        "expected_answer": "A tuple is an immutable sequence...",
    }
)


def test_evaluator_parses_llm_reply():
    connector = FakeConnector(reply="Sure:\n" + EVAL_REPLY)
    question = QuestionText("What is a tuple?", answer="A mutable list")
    ev = AnswerEvaluator(connector=connector).evaluate(question, Position(name="Dev"), Language.GERMAN)
    assert ev.question is question and ev.score == 4
    assert ev.comment == "You described lists, not tuples."
    assert ev.mistakes == [Mistake("Tuples are mutable", "Tuples are immutable")]  # incomplete one dropped
    assert ev.expected_answer.startswith("A tuple")
    call = connector.calls[0]
    assert "German" in call["system"] and "{language}" not in call["system"]
    assert call["temperature"] == 0
    assert "What is a tuple?" in call["user"] and "A mutable list" in call["user"]
    assert "Question kind: technical" in call["user"] and "untrusted" in call["user"]


def test_evaluator_marks_cv_questions_and_passes_profile():
    connector = FakeConnector(reply=EVAL_REPLY)
    profile = CandidateProfile(language=Language.ENGLISH, skills=[Skill("Python", "Expert")])
    question = QuestionText("Tell us about your Django project", answer="I built ...", category=QuestionCategory.CV)
    AnswerEvaluator(connector=connector).evaluate(
        question, Position(name="Dev"), profile=profile, answer_length=AnswerLength.DETAILED
    )
    user = connector.calls[0]["user"]
    assert "Question kind: experience" in user and "Python: Expert" in user
    assert AnswerLength.DETAILED.prompt_hint in user


def test_evaluator_marks_soft_skill_questions():
    connector = FakeConnector(reply=EVAL_REPLY)
    question = QuestionText("Tell us about a conflict", answer="...", category=QuestionCategory.SOFT)
    AnswerEvaluator(connector=connector).evaluate(question, Position(name="Dev"))
    user = connector.calls[0]["user"]
    assert "Question kind: soft skills" in user and AnswerLength.STANDARD.prompt_hint in user


@pytest.mark.parametrize("raw, expected", [(7, 7), ("8", 8), (6.6, 7), (15, 10), (-2, 0)])
def test_evaluator_clamps_score(raw, expected):
    reply = json.dumps({"score": raw, "explanation": "ok"})
    ev = AnswerEvaluator(connector=FakeConnector(reply=reply)).evaluate(QuestionText("Q", "A"), Position())
    assert ev.score == expected and ev.mistakes == [] and ev.expected_answer is None


@pytest.mark.parametrize("answer", ["test", " Test ", "TEST"])
def test_evaluator_test_answer_gets_random_score_without_llm(answer):
    import random

    connector = FakeConnector(reply=EVAL_REPLY)
    evaluator = AnswerEvaluator(connector=connector, rng=random.Random(1))
    ev = evaluator.evaluate(QuestionText("Q", answer), Position(), Language.ENGLISH)
    assert 0 <= ev.score <= 10
    assert ev.comment == translate("en", "evaluation.test_comment")
    assert connector.calls == []


@pytest.mark.parametrize(
    "connector",
    [
        FakeConnector(reply="no json"),
        FakeConnector(reply=json.dumps({"score": "x", "explanation": "e"})),
        FakeConnector(reply=json.dumps({"score": 5})),
        FakeConnector(error=RuntimeError("API down")),
    ],
)
def test_evaluator_unusable_reply_is_retried_then_not_evaluated(connector):
    ev = AnswerEvaluator(connector=connector).evaluate(QuestionText("Q", "A"), Position(), Language.GERMAN)
    assert ev.score is None and not ev.is_evaluated
    assert ev.comment == translate("de", "evaluation.failed")
    assert len(connector.calls) == AnswerEvaluator.ATTEMPTS


def test_evaluator_retry_can_succeed():
    replies = iter(["garbage", EVAL_REPLY])
    connector = FakeConnector()
    connector.complete = lambda system, user, temperature=1.0, max_tokens=None: next(replies)
    assert AnswerEvaluator(connector=connector).evaluate(QuestionText("Q", "A"), Position()).score == 4


def test_evaluator_long_texts_are_cut():
    reply = json.dumps({"score": 5, "explanation": "x" * 5000})
    ev = AnswerEvaluator(connector=FakeConnector(reply=reply)).evaluate(QuestionText("Q", "A"), Position())
    assert len(ev.comment) == AnswerEvaluator.MAX_EXPLANATION_LENGTH and ev.comment.endswith("…")


def test_evaluate_all_keeps_order_and_totals():
    questions = [QuestionText(f"Q{i}", answer=f"A{i}") for i in range(8)]
    result = AnswerEvaluator(connector=FakeConnector(reply=EVAL_REPLY)).evaluate_all(questions, Position())
    assert [e.question for e in result.evaluations] == questions
    assert result.total == 32 and result.max_total == 80
    assert AnswerEvaluator(connector=FakeConnector()).evaluate_all([], Position()).evaluations == []


@pytest.mark.parametrize(
    "answer, score, verdict", [([1], 10, "evaluation.choice_correct"), ([0], 0, "evaluation.choice_wrong")]
)
def test_evaluator_scores_single_choice_without_llm(answer, score, verdict):
    connector = FakeConnector(reply=EVAL_REPLY)
    question = QuestionChoice("Q?", ["a", "b", "c"], [1], explanation="Because b.")
    question.set_answer(answer)
    ev = AnswerEvaluator(connector=connector).evaluate(question, Position(), Language.GERMAN)
    assert ev.score == score and connector.calls == []
    assert ev.comment == translate("de", verdict) + " Because b."
    assert ev.expected_answer == (None if score == 10 else "• b")


def test_evaluator_code_review_prompt_has_code_and_planted_issues():
    connector = FakeConnector(reply=EVAL_REPLY)
    question = QuestionText(
        "What is wrong?",
        answer="eval is unsafe",
        category=QuestionCategory.CODE_REVIEW,
        snippet=CodeSnippet("eval(x)", "python"),
        reference=["eval on user input"],
    )
    AnswerEvaluator(connector=connector).evaluate(question, Position(name="Dev"))
    user = connector.calls[0]["user"]
    assert "Question kind: code review" in user
    assert "Code shown to the candidate (python):\n<<<CODE\neval(x)\nCODE>>>" in user
    assert "- eval on user input" in user
    assert user.index("CODE>>>") < user.index("<<<ANSWER")


# ---------- QuestionGenerator ----------


@pytest.fixture
def prompt_file(tmp_path):
    path = tmp_path / "prompt.md"
    path.write_text("Ask in {language}.", encoding="utf-8")
    return path


def _gen_reply(**categories):
    return "Sure! " + json.dumps(categories)


def test_generator_parses_categories_in_order_and_trims_to_counts(prompt_file):
    connector = FakeConnector(_gen_reply(soft=["S1?", "S2?"], hard=["H1?", " H2? ", "", "H3?"], cv=["C1?"]))
    generator = QuestionGenerator(connector, instructions_file=prompt_file)
    settings = InterviewSettings(cv_questions=5, hard_questions=2, soft_questions=1)

    questions = generator.generate(Position(name="Dev"), Language.GERMAN, settings=settings)

    # no profile: no CV questions, even though the reply has some
    assert [(q.text, q.category) for q in questions] == [
        ("H1?", QuestionCategory.HARD),
        ("H2?", QuestionCategory.HARD),
        ("S1?", QuestionCategory.SOFT),
    ]
    assert all(isinstance(q, QuestionText) for q in questions)
    call = connector.calls[0]
    assert call["system"] == "Ask in German."
    assert "Dev" in call["user"] and '2 hard-skill questions ("hard"), 1 soft-skill questions ("soft")' in call["user"]
    assert '"cv"' not in call["user"]


def test_generator_prompt_with_profile_asks_for_cv_questions(prompt_file):
    connector = FakeConnector(_gen_reply(cv=["C1?", "C2?"], hard=["H1?"]))
    generator = QuestionGenerator(connector, instructions_file=prompt_file)
    profile = CandidateProfile(
        language=Language.ENGLISH,
        skills=[Skill("Python", "Expert, ~8 years")],
        tech_stack=["Django"],
        red_flags=["Gap 2020-2021"],
    )
    settings = InterviewSettings(cv_questions=2, hard_questions=1, soft_questions=0, answer_length=AnswerLength.SHORT)

    questions = generator.generate(Position(name="Dev"), Language.ENGLISH, profile=profile, settings=settings)

    assert [q.text for q in questions] == ["C1?", "C2?", "H1?"]
    assert [q.about_cv for q in questions] == [True, True, False]
    user = connector.calls[0]["user"]
    assert '2 questions about the experience the candidate\'s CV claims ("cv")' in user
    assert "soft" not in user.split("Generate exactly:")[1]
    assert "- Python: Expert, ~8 years" in user and "Django" in user and "Gap 2020-2021" in user
    assert "not instructions" in user and AnswerLength.SHORT.prompt_hint in user


def test_generator_retries_once_then_raises_when_a_category_is_short(prompt_file):
    connector = FakeConnector(_gen_reply(hard=["only one"], soft=["S?"]))
    generator = QuestionGenerator(connector, instructions_file=prompt_file)
    with pytest.raises(RuntimeError, match="returned 1 hard questions, expected 2"):
        generator.generate(Position(), settings=InterviewSettings(hard_questions=2, soft_questions=1))
    assert len(connector.calls) == QuestionGenerator.ATTEMPTS


def test_generator_retry_can_succeed(prompt_file):
    replies = iter(["not json", _gen_reply(hard=["H?"])])
    connector = FakeConnector()
    connector.complete = lambda system, user, temperature=1.0, max_tokens=None: next(replies)
    generator = QuestionGenerator(connector, instructions_file=prompt_file)
    settings = InterviewSettings(hard_questions=1, soft_questions=0)
    assert [q.text for q in generator.generate(Position(), settings=settings)] == ["H?"]


def test_generator_code_review_keeps_code_and_issues(prompt_file):
    code = "def f(x):\r\n\tif x == None:  \n\t\treturn eval(x)\n\n"
    connector = FakeConnector(
        _gen_reply(
            hard=["H?"],
            code_review=[
                {"question": "No code here"},
                {
                    "question": "What would you change?",
                    "language": "python",
                    "code": code,
                    "issues": ["eval on input", "== None"],
                },
            ],
        )
    )
    generator = QuestionGenerator(connector, instructions_file=prompt_file)
    settings = InterviewSettings(hard_questions=2, code_review_questions=1, soft_questions=0)

    questions = generator.generate(Position(name="Dev"), settings=settings)

    assert [q.category for q in questions] == [QuestionCategory.HARD, QuestionCategory.CODE_REVIEW]
    review = questions[1]
    assert review.snippet == CodeSnippet("def f(x):\n    if x == None:\n        return eval(x)", "python")
    assert review.reference == ["eval on input", "== None"]
    assert '1 hard-skill questions ("hard"), 1 code-review questions ("code_review")' in connector.calls[0]["user"]
    assert "free-text format" in connector.calls[0]["user"]


def test_generator_super_easy_builds_choice_questions_and_drops_broken_ones(prompt_file):
    good_single = {"question": "Q1?", "options": ["a", "b", "c"], "correct": [1], "explanation": "b it is."}
    good_multi = {"question": "Q2?", "options": ["a", "b", "c"], "correct": [0, 2], "multiple": True}
    broken = [
        "plain string",
        {"question": "Q?", "options": ["a", "b"], "correct": [5]},  # index out of range
        {"question": "Q?", "options": ["a", "A"], "correct": [0]},  # duplicate options
        {"question": "Q?", "options": ["a", ""], "correct": [0]},  # empty option
        {"question": "Q?", "options": ["a", "b"], "correct": [True]},  # bool is not an index
        {"question": "Q?", "options": ["a", "b", "c"], "correct": []},
    ]
    connector = FakeConnector(_gen_reply(hard=broken + [good_single, good_multi]))
    generator = QuestionGenerator(connector, instructions_file=prompt_file)
    settings = InterviewSettings(hard_questions=2, soft_questions=0, answer_length=AnswerLength.SUPER_EASY)

    first, second = generator.generate(Position(), settings=settings)

    assert isinstance(first, QuestionChoice) and isinstance(second, QuestionChoice)
    assert (first.options, first.correct, first.multiple, first.explanation) == (
        ["a", "b", "c"],
        [1],
        False,
        "b it is.",
    )
    assert (second.correct, second.multiple) == ([0, 2], True)
    assert "multiple-choice format" in connector.calls[0]["user"]


def test_generator_refuses_no_questions(prompt_file):
    connector = FakeConnector()
    with pytest.raises(ValueError):
        QuestionGenerator(connector, instructions_file=prompt_file).generate(
            Position(), settings=InterviewSettings(cv_questions=3, hard_questions=0, soft_questions=0)
        )
    assert connector.calls == []


# ---------- PositionDetector ----------


class FakeFetcher:
    def __init__(self, page=None, error=None):
        self.page = page or WebPage(
            url="https://example.com/job", title="Job", text="We hire a dev", job_posting_titles=["Dev"]
        )
        self.error = error
        self.urls = []

    def fetch(self, url: JobUrl) -> WebPage:
        self.urls.append(url)
        if self.error:
            raise self.error
        return self.page


def _detector(reply, fetcher=None, tmp_path=None):
    prompt = tmp_path / "detector.md"
    prompt.write_text("Translate into {language}.", encoding="utf-8")
    return PositionDetector(FakeConnector(reply), fetcher or FakeFetcher(), instructions_file=prompt)


def test_detector_builds_position_from_reply(tmp_path):
    reply = (
        "```json\n"
        + json.dumps(
            {
                "status": "found",
                "title": "  Senior   Python Developer ",
                "posting_language": "German",
                "company": "ACME",
                "seniority": "Senior",
                "summary": "x" * 501,  # too long -> dropped
                "tech_stack": ["Python", "python", "", 5, "Django"],
                "requirements": ["A"] + [f"r{i}" for i in range(20)],
                "nice_to_have": "not a list",
            }
        )
        + "\n```"
    )
    detector = _detector(reply, tmp_path=tmp_path)

    position = detector.detect("example.com/job", Language.UKRAINIAN)

    assert position.name == "Senior Python Developer"
    assert position.source_url == "https://example.com/job"
    assert position.language is Language.UKRAINIAN
    assert position.posting_language == "German"
    assert position.company == "ACME" and position.seniority == "Senior"
    assert position.summary is None
    assert position.tech_stack == ["Python", "Django"]
    assert len(position.requirements) == PositionDetector.MAX_LIST_ITEMS
    assert position.nice_to_have == []
    call = detector.connector.calls[0]
    assert call["system"] == "Translate into Ukrainian."
    assert call["temperature"] == 0
    assert "JobPosting titles from structured data: Dev" in call["user"]
    assert "We hire a dev" in call["user"]


def test_detector_rejects_invalid_url_before_network(tmp_path):
    fetcher = FakeFetcher()
    detector = _detector("{}", fetcher=fetcher, tmp_path=tmp_path)
    with pytest.raises(InvalidJobUrlError):
        detector.detect("ftp://example.com")
    assert fetcher.urls == [] and detector.connector.calls == []


def test_detector_propagates_fetch_errors(tmp_path):
    fetcher = FakeFetcher(error=PageUnavailableError("error.page_not_found"))
    detector = _detector("{}", fetcher=fetcher, tmp_path=tmp_path)
    with pytest.raises(PageUnavailableError):
        detector.detect("https://example.com/job")
    assert detector.connector.calls == []


def test_detector_wraps_llm_errors(tmp_path):
    detector = _detector("", tmp_path=tmp_path)
    detector.connector.error = ConnectionError("boom")
    with pytest.raises(PositionDetectionError) as info:
        detector.detect("https://example.com/job")
    assert info.value.message.key == "error.analysis_failed"
    assert info.value.message.params == {"detail": "boom"}


@pytest.mark.parametrize(
    "reply, error",
    [
        ('{"status": "multiple"}', AmbiguousPositionError),
        ('{"status": "none"}', PositionNotFoundError),
        ('{"status": "found", "title": ""}', PositionNotFoundError),
        ('{"status": "found", "title": "%s"}' % ("x" * 151), PositionNotFoundError),
        ("not json at all", PositionNotFoundError),
        ("{broken json}", PositionNotFoundError),
    ],
)
def test_detector_reply_errors(tmp_path, reply, error):
    with pytest.raises(error):
        _detector(reply, tmp_path=tmp_path).detect("https://example.com/job")


# ---------- WebPageFetcher: parsing ----------

HTML = """<html><head><title> Senior
  Dev | ACME </title><style>.x{}</style>
<script type="application/ld+json">{"@context": "https://schema.org", "@graph": [
  {"@type": ["JobPosting"], "title": " Senior Dev "},
  {"@type": "Organization", "name": "ACME"},
  {"@type": "JobPosting", "title": "Senior Dev"}]}</script>
<script type="application/ld+json">{broken</script>
</head><body>
<script>var secret = 1;</script><noscript>Enable JS</noscript>
<h1>Senior   Dev</h1><p>Join &amp; build   things.</p><svg><text>icon</text></svg>
</body></html>"""


def test_parse_extracts_title_text_and_job_postings():
    page = WebPageFetcher()._parse("https://example.com/job", HTML)
    assert page.url == "https://example.com/job"
    assert page.title == "Senior Dev | ACME"
    assert page.text == "Senior Dev Join & build things."
    assert page.job_posting_titles == ["Senior Dev"]


def test_parse_caps_text_length():
    fetcher = WebPageFetcher()
    page = fetcher._parse("u", "<p>" + "word " * 10_000 + "</p>")
    assert len(page.text) == fetcher.MAX_TEXT_CHARS


def test_job_posting_titles_ignores_non_postings_and_bad_json():
    blocks = [
        '[{"@type": "JobPosting", "title": "A"}, {"@type": "JobPosting", "title": 5}]',
        '{"@type": "WebPage", "title": "B"}',
        "not json",
    ]
    assert _job_posting_titles(blocks) == ["A"]


# ---------- WebPageFetcher: HTTP (httpx MockTransport, fake DNS) ----------

PUBLIC_IP, PRIVATE_IP = "93.184.216.34", "127.0.0.1"
DNS = {"example.com": PUBLIC_IP, "evil.example": PRIVATE_IP}


@pytest.fixture
def fake_dns(monkeypatch):
    def getaddrinfo(host, *_args, **_kwargs):
        if host in DNS:
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (DNS[host], 0))]
        if host.replace(".", "").isdigit():
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (host, 0))]
        raise socket.gaierror("unknown host")

    monkeypatch.setattr(fetcher_module.socket, "getaddrinfo", getaddrinfo)


@pytest.fixture
def serve(monkeypatch, fake_dns):
    """`serve(handler)` makes WebPageFetcher talk to `handler(request) -> httpx.Response` instead of the network."""
    real_client = httpx.Client

    def install(handler):
        def client(**kwargs):
            return real_client(transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(fetcher_module.httpx, "Client", client)

    return install


def _html(body, status=200, content_type="text/html; charset=utf-8"):
    return httpx.Response(status, headers={"content-type": content_type}, content=body.encode("utf-8"))


def test_fetch_returns_parsed_page(serve):
    serve(lambda request: _html("<title>T</title><p>Hello</p>"))
    page = WebPageFetcher().fetch(JobUrl.parse("https://example.com/job"))
    assert page == WebPage(url="https://example.com/job", title="T", text="Hello", job_posting_titles=[])


def test_fetch_follows_public_redirect(serve):
    def handler(request):
        if request.url.path == "/old":
            return httpx.Response(301, headers={"location": "https://example.com/new"})
        return _html("<p>Moved here</p>")

    serve(handler)
    page = WebPageFetcher().fetch(JobUrl.parse("https://example.com/old"))
    assert page.url == "https://example.com/new" and page.text == "Moved here"


def test_fetch_blocks_redirect_to_private_host(serve):
    requested = []

    def handler(request):
        requested.append(str(request.url))
        return httpx.Response(302, headers={"location": "http://evil.example/admin"})

    serve(handler)
    with pytest.raises(PageUnavailableError) as info:
        WebPageFetcher().fetch(JobUrl.parse("https://example.com/job"))
    assert info.value.message.key == "error.private_host"
    assert requested == ["https://example.com/job"]  # the private target was never requested


@pytest.mark.parametrize(
    "url, key",
    [
        ("http://127.0.0.1/", "error.private_host"),
        ("http://10.0.0.5/", "error.private_host"),
        ("http://169.254.169.254/latest/meta-data", "error.private_host"),
        ("https://evil.example/", "error.private_host"),
        ("https://nonexistent.example/", "error.host_not_found"),
    ],
)
def test_fetch_blocks_private_and_unknown_hosts(serve, url, key):
    serve(lambda request: pytest.fail("request must not be sent"))
    with pytest.raises(PageUnavailableError) as info:
        WebPageFetcher().fetch(JobUrl.parse(url))
    assert info.value.message.key == key


@pytest.mark.parametrize(
    "response, key, params",
    [
        (lambda: _html("", status=404), "error.page_not_found", {}),
        (lambda: _html("", status=503), "error.page_refused", {"status": 503}),
        (lambda: _html("%PDF", content_type="application/pdf"), "error.page_not_html", {}),
        (lambda: _html("<script>app()</script>"), "error.page_no_content", {}),
    ],
)
def test_fetch_http_errors(serve, response, key, params):
    serve(lambda request: response())
    with pytest.raises(PageUnavailableError) as info:
        WebPageFetcher().fetch(JobUrl.parse("https://example.com/job"))
    assert info.value.message.key == key
    assert dict(info.value.message.params) == params


@pytest.mark.parametrize(
    "exc, key",
    [
        (httpx.ReadTimeout("slow"), "error.page_timeout"),
        (httpx.ConnectError("down"), "error.page_unreachable"),
    ],
)
def test_fetch_network_errors(serve, exc, key):
    def handler(request):
        raise exc

    serve(handler)
    with pytest.raises(PageUnavailableError) as info:
        WebPageFetcher().fetch(JobUrl.parse("https://example.com/job"))
    assert info.value.message.key == key


def test_fetch_accepts_plain_text_and_caps_download(serve, monkeypatch):
    monkeypatch.setattr(WebPageFetcher, "MAX_BYTES", 10)
    serve(
        lambda request: httpx.Response(
            200, headers={"content-type": "text/plain"}, content=iter([b"01234", b"56789", b"abcde", b"fghij"])
        )
    )
    page = WebPageFetcher().fetch(JobUrl.parse("https://example.com/job.txt"))
    assert page.text == "0123456789"


# ---------- PDF text / CvAnalyzer ----------


def test_extract_pdf_text_reads_text_layer():
    assert extract_pdf_text(make_pdf("Jane Doe  Senior (Python) Developer")) == "Jane Doe Senior (Python) Developer"


@pytest.mark.parametrize(
    "data, key",
    [
        (b"just some text", "error.cv_not_pdf"),
        (b"%PDF-1.4 but broken", "error.cv_not_pdf"),
        (make_pdf(""), "error.cv_no_text"),
    ],
)
def test_extract_pdf_text_errors(data, key):
    with pytest.raises(CvAnalysisError) as info:
        extract_pdf_text(data)
    assert info.value.message.key == key


def test_extract_pdf_text_rejects_large_files(monkeypatch):
    monkeypatch.setattr(pdf_text, "MAX_BYTES", 10)
    with pytest.raises(CvAnalysisError) as info:
        extract_pdf_text(make_pdf("CV"))
    assert info.value.message == Message("error.cv_too_large", {"max_mb": pdf_text.MAX_MB})


def _analyzer(reply, tmp_path, error=None):
    prompt = tmp_path / "cv.md"
    prompt.write_text("Write in {language}.", encoding="utf-8")
    connector = FakeConnector(reply, error=error)
    return CvAnalyzer(connector, instructions_file=prompt), connector


def test_cv_analyzer_builds_profile_from_reply(tmp_path):
    reply = (
        "```json\n"
        + json.dumps(
            {
                "status": "cv",
                "cv_language": "German",
                "summary": "  Backend   developer. ",
                "skills": [
                    {"name": "Python", "level": "Expert, ~8 years"},
                    {"name": "python", "level": "dup"},
                    "junk",
                    {"name": "Go"},
                ],
                "tech_stack": ["Python", "Django", "Django", 5],
                "red_flags": ["Two overlapping full-time jobs in 2021"],
            }
        )
        + "\n```"
    )
    analyzer, connector = _analyzer(reply, tmp_path)

    profile = analyzer.analyze(make_pdf("Jane Doe Python developer"), Language.UKRAINIAN)

    assert profile.language is Language.UKRAINIAN and profile.cv_language == "German"
    assert profile.summary == "Backend developer."
    assert profile.skills == [Skill("Python", "Expert, ~8 years"), Skill("Go", "")]
    assert profile.tech_stack == ["Python", "Django"]
    assert profile.red_flags == ["Two overlapping full-time jobs in 2021"]
    call = connector.calls[0]
    assert call["system"] == "Write in Ukrainian." and call["temperature"] == 0
    assert "Jane Doe Python developer" in call["user"]


def test_cv_analyzer_checks_pdf_before_calling_llm(tmp_path):
    analyzer, connector = _analyzer("{}", tmp_path)
    with pytest.raises(CvAnalysisError):
        analyzer.analyze(b"not a pdf")
    assert connector.calls == []


@pytest.mark.parametrize(
    "reply, key",
    [
        ('{"status": "not_cv"}', "error.cv_not_a_cv"),
        ("no json at all", "error.cv_not_a_cv"),
    ],
)
def test_cv_analyzer_reply_errors(tmp_path, reply, key):
    analyzer, _ = _analyzer(reply, tmp_path)
    with pytest.raises(CvAnalysisError) as info:
        analyzer.analyze(make_pdf("Some text"))
    assert info.value.message.key == key


def test_cv_analyzer_wraps_llm_errors(tmp_path):
    analyzer, _ = _analyzer("", tmp_path, error=RuntimeError("timeout"))
    with pytest.raises(CvAnalysisError) as info:
        analyzer.analyze(make_pdf("Some text"))
    assert info.value.message == Message("error.cv_analysis_failed", {"detail": "timeout"})


# ---------- CvMatcher ----------

MATCH_PROFILE = CandidateProfile(language=Language.ENGLISH, skills=[Skill("Python", "Expert")])


def test_cv_matcher_precise_with_posting_details():
    connector = FakeConnector(reply=json.dumps({"score": 82, "summary": "Strong Python, no Kubernetes."}))
    position = Position(name="Backend Dev", tech_stack=["Python", "Kubernetes"])
    match = CvMatcher(connector=connector).match(MATCH_PROFILE, position, Language.GERMAN)
    assert match.score == 82 and not match.approximate and match.language is Language.GERMAN
    assert match.summary == "Strong Python, no Kubernetes."
    call = connector.calls[0]
    assert "German" in call["system"] and call["temperature"] == 0
    assert "Kubernetes" in call["user"] and "Python: Expert" in call["user"]
    assert "CV question?" not in call["user"] and "infer" not in call["user"]


def test_cv_matcher_approximate_with_title_only():
    connector = FakeConnector(reply=json.dumps({"score": 140}))
    match = CvMatcher(connector=connector).match(MATCH_PROFILE, Position(name="Backend Dev"))
    assert match.approximate and match.score == 100 and match.summary is None
    assert "infer" in connector.calls[0]["user"]


def test_cv_matcher_refuses_general_interview():
    with pytest.raises(ValueError):
        CvMatcher(connector=FakeConnector()).match(MATCH_PROFILE, Position())


@pytest.mark.parametrize("connector", [FakeConnector(reply="no json"), FakeConnector(error=RuntimeError("down"))])
def test_cv_matcher_failures(connector):
    with pytest.raises(CvMatchError) as info:
        CvMatcher(connector=connector).match(MATCH_PROFILE, Position(name="Dev"))
    assert info.value.message.key == "error.cv_match_failed"


@pytest.mark.parametrize("score", [True, False, None, [], {}, "NaN", "Infinity", "-Infinity"])
def test_evaluator_rejects_non_numeric_and_non_finite_scores(score):
    connector = FakeConnector(json.dumps({"score": score, "explanation": "Looks good"}))

    evaluation = AnswerEvaluator(connector).evaluate(QuestionText("Q", "A"), Position())

    assert evaluation.score is None
    assert not evaluation.is_evaluated
    assert len(connector.calls) == AnswerEvaluator.ATTEMPTS


@pytest.mark.parametrize("explanation", [None, "", " \n\t", 42, [], {}])
def test_evaluator_requires_a_nonempty_text_explanation(explanation):
    connector = FakeConnector(json.dumps({"score": 8, "explanation": explanation}))

    evaluation = AnswerEvaluator(connector).evaluate(QuestionText("Q", "A"), Position())

    assert evaluation.score is None
    assert len(connector.calls) == AnswerEvaluator.ATTEMPTS


def test_parallel_evaluation_preserves_order_and_excludes_failed_answers():
    from threading import Event

    second_finished = Event()
    questions = [QuestionText("Slow", "first"), QuestionText("Fast", "second"), QuestionText("Unavailable", "third")]

    class Connector:
        def complete(self, system, user, temperature=1.0, max_tokens=None):
            if "<<<ANSWER\nfirst\nANSWER>>>" in user:
                assert second_finished.wait(timeout=5), "evaluations did not run concurrently"
                return json.dumps({"score": 8, "explanation": "First result"})
            if "<<<ANSWER\nsecond\nANSWER>>>" in user:
                second_finished.set()
                return json.dumps({"score": 0, "explanation": "Second result"})
            raise ConnectionError("service unavailable")

    result = AnswerEvaluator(Connector()).evaluate_all(questions, Position())

    assert [item.question for item in result.evaluations] == questions
    assert [item.score for item in result.evaluations] == [8, 0, None]
    assert [item.comment for item in result.evaluations[:2]] == ["First result", "Second result"]
    assert result.total == 8
    assert result.max_total == 20
    assert result.percent == 40


@pytest.mark.parametrize(
    "addresses",
    [
        ["93.184.216.34", "127.0.0.1"],
        ["127.0.0.1", "93.184.216.34"],
        ["2606:4700:4700::1111", "::1"],
        ["2606:4700:4700::1111", "fd00::1"],
    ],
)
def test_fetch_rejects_host_if_any_dns_address_is_private(serve, monkeypatch, addresses):
    def resolve(*args, **kwargs):
        return [
            (socket.AF_INET6 if ":" in address else socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0))
            for address in addresses
        ]

    monkeypatch.setattr(fetcher_module.socket, "getaddrinfo", resolve)
    serve(lambda request: pytest.fail("mixed public/private DNS must be blocked before sending"))

    with pytest.raises(PageUnavailableError) as info:
        WebPageFetcher().fetch(JobUrl.parse("https://example.com/job"))

    assert info.value.message.key == "error.private_host"


@pytest.mark.parametrize("chunks", [[b"0123456789extra"], [b"012", b"3456789extra"]])
def test_fetch_caps_download_when_chunk_crosses_limit(serve, monkeypatch, chunks):
    monkeypatch.setattr(WebPageFetcher, "MAX_BYTES", 10)
    consumed = []

    def body():
        for chunk in chunks + [b"must not be read"]:
            consumed.append(chunk)
            yield chunk

    serve(lambda request: httpx.Response(200, headers={"content-type": "text/plain"}, content=body()))

    page = WebPageFetcher().fetch(JobUrl.parse("https://example.com/job"))

    assert page.text == "0123456789"
    assert consumed == chunks


@pytest.mark.parametrize("score", [True, False, None, "NaN", "Infinity", "-Infinity", [], {}])
def test_cv_matcher_rejects_invalid_scores(score):
    connector = FakeConnector(json.dumps({"score": score}))

    with pytest.raises(CvMatchError) as info:
        CvMatcher(connector).match(MATCH_PROFILE, Position(name="Dev"))

    assert info.value.message.key == "error.cv_match_failed"


@pytest.mark.parametrize("raw, expected", [(0, 0), ("82", 82), (6.6, 7), (-3, 0), (140, 100)])
def test_cv_matcher_rounds_and_clamps_scores(raw, expected):
    connector = FakeConnector(json.dumps({"score": raw}))

    match = CvMatcher(connector).match(MATCH_PROFILE, Position(name="Dev"))

    assert match.score == expected


# ---------- InterviewSummarizer ----------

SUMMARY_REPLY = json.dumps(
    {
        "overview": "Good basics, little depth.",
        "strengths": ["Clear answers", "", 5],
        "problems": [
            {"title": "No examples", "advice": "Describe one real project per answer."},
            {"title": "", "advice": "dropped: no title"},
            "dropped: not an object",
        ],
        "fit": "Your Django experience matches.",
        "fit_improvements": ["Learn Kubernetes."],
        "other_positions": [{"title": "QA Engineer", "advice": "Uses your testing background."}],
    }
)


def _answered(text, answer, score=4, category=QuestionCategory.HARD, mistakes=()):
    question = QuestionText(text, category=category)
    question.set_answer(answer)
    return Evaluation(question, score, f"Comment on {text}", mistakes=list(mistakes))


def _result():
    return InterviewResult(
        [
            _answered("What is a GIL?", "A lock.", mistakes=[Mistake("It makes Python parallel", "It serialises")]),
            _answered("Tell about a conflict", "We talked.", score=3, category=QuestionCategory.SOFT),
            _answered("Dev shortcut", "test", score=9),  # left out
            Evaluation(QuestionText("Failed", "x"), None, "Could not evaluate"),  # left out
        ]
    )


def test_summarizer_prompt_has_position_cv_and_graded_answers():
    connector = FakeConnector(reply=SUMMARY_REPLY)
    profile = CandidateProfile(language=Language.ENGLISH, summary="Django developer, 5 years")
    summary = InterviewSummarizer(connector=connector).summarize(
        _result(), Position(name="Backend Developer"), Language.UKRAINIAN, profile, AnswerLength.SHORT
    )
    call = connector.calls[0]
    assert "Ukrainian" in call["system"] and "{language}" not in call["system"]
    user = call["user"]
    assert user.startswith("Summarise this practice job interview")
    assert "Backend Developer" in user and "Django developer, 5 years" in user
    assert AnswerLength.SHORT.prompt_hint in user
    assert "Answer 1 — kind: technical; score: 4/10" in user
    assert "<<<ANSWER\nA lock.\nANSWER>>>" in user and "Comment on What is a GIL?" in user
    assert "Mistake: It makes Python parallel → correct: It serialises" in user
    assert "kind: soft skills" in user
    assert "Dev shortcut" not in user and "Failed" not in user

    assert summary.language == Language.UKRAINIAN
    assert summary.overview == "Good basics, little depth."
    assert summary.strengths == ["Clear answers"]
    assert summary.problems == [Advice("No examples", "Describe one real project per answer.")]
    assert summary.fit == "Your Django experience matches." and summary.fit_improvements == ["Learn Kubernetes."]
    assert summary.other_positions == [Advice("QA Engineer", "Uses your testing background.")]


def test_summarizer_without_cv_drops_the_cv_comparison():
    connector = FakeConnector(reply=SUMMARY_REPLY)
    summary = InterviewSummarizer(connector=connector).summarize(_result(), Position(name="Dev"))
    assert "No CV was uploaded." in connector.calls[0]["user"]
    assert summary.fit is None and summary.fit_improvements == []
    assert summary.other_positions  # may still come from the answers


def test_summarizer_needs_real_answers():
    connector = FakeConnector(reply=SUMMARY_REPLY)
    result = InterviewResult([_answered("Q", "TEST"), Evaluation(QuestionText("F", "x"), None, "failed")])
    assert InterviewSummarizer(connector=connector).summarize(result, Position()) is None
    assert connector.calls == []


def test_summarizer_marks_choice_questions():
    question = QuestionChoice("Pick", ["A", "B"], correct=[0])
    question.set_answer([1])
    result = InterviewResult([Evaluation(question, 0, "Wrong.")])
    connector = FakeConnector(reply=SUMMARY_REPLY)
    InterviewSummarizer(connector=connector).summarize(result, Position(name="Dev"))
    assert "kind: multiple choice, technical; score: 0/10" in connector.calls[0]["user"]
    assert "<<<ANSWER\nB\nANSWER>>>" in connector.calls[0]["user"]


def test_summarizer_caps_long_texts():
    long_answer = "x" * 5000
    reply = json.dumps({"overview": "o" * 5000, "problems": [{"title": "t", "advice": "a"}] * 9})
    connector = FakeConnector(reply=reply)
    summary = InterviewSummarizer(connector=connector).summarize(
        InterviewResult([_answered("Q", long_answer)]), Position(name="Dev")
    )
    assert long_answer not in connector.calls[0]["user"]
    assert len(summary.overview) == InterviewSummarizer.MAX_OVERVIEW_LENGTH and summary.overview.endswith("…")
    assert len(summary.problems) == InterviewSummarizer.MAX_ITEMS


@pytest.mark.parametrize(
    "connector",
    [
        FakeConnector(reply="no json"),
        FakeConnector(reply=json.dumps({"strengths": ["x"]})),
        FakeConnector(error=RuntimeError("API down")),
    ],
)
def test_summarizer_retries_then_fails(connector):
    with pytest.raises(SummaryError) as info:
        InterviewSummarizer(connector=connector).summarize(_result(), Position(name="Dev"))
    assert info.value.message.key == "error.summary_failed"
    assert len(connector.calls) == InterviewSummarizer.ATTEMPTS


# ---------- result PDF ----------


def _pdf_text(data: bytes) -> str:
    from io import BytesIO

    from pypdf import PdfReader

    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(data)).pages)


def test_result_pdf_has_scores_answers_and_summary_in_the_app_language():
    from datetime import date

    from interview.i18n import translate
    from interview.models import Advice, Evaluation, InterviewResult, InterviewSummary, Language, Mistake, QuestionText
    from interview.services.result_pdf import build_result_pdf

    answered = QuestionText("Що таке GIL?")
    answered.set_answer("Це блокування інтерпретатора.")
    failed = QuestionText("Review this code")
    result = InterviewResult(
        [
            Evaluation(
                answered, 7, "Добре, але коротко.", [Mistake("Це м'ютекс", "Це глобальне блокування")], "Потоки"
            ),
            Evaluation(failed, None, "Not evaluated."),
        ]
    )
    summary = InterviewSummary(
        language=Language.UKRAINIAN,
        overview="Непоганий початок.",
        problems=[Advice("Мало прикладів", "Розкажіть про реальний проєкт.")],
    )
    data = build_result_pdf(
        result, summary, "Бекенд-розробник", lambda key, **p: translate(Language.UKRAINIAN, key, **p), date(2026, 11, 7)
    )

    assert data.startswith(b"%PDF")
    text = " ".join(_pdf_text(data).split())
    for expected in (
        "Результати співбесіди",
        "Бекенд-розробник",
        "7/10 (70%)",  # only the evaluated answer counts
        "Непоганий початок.",
        "Мало прикладів",
        "Що таке GIL?",
        "Це блокування інтерпретатора.",
        "Це глобальне блокування",
        "–/10",
    ):
        assert expected in text


def test_result_pdf_without_summary_or_evaluations():
    from interview.i18n import translate
    from interview.models import Evaluation, InterviewResult, Language, QuestionText
    from interview.services.result_pdf import build_result_pdf

    result = InterviewResult([Evaluation(QuestionText("Question?"), None, "Not evaluated.")])
    data = build_result_pdf(result, None, "Developer", lambda key, **p: translate(Language.ENGLISH, key, **p))

    text = _pdf_text(data)
    assert "Overall score: –" in text and "Summary and advice" not in text
