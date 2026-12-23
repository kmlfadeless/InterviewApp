# CLAUDE.md

## Commands

- Install / sync deps: `uv sync` (add deps with `uv add <pkg>`, never edit `dependencies` by hand)
- Run the app: `uv run streamlit run app.py`
- Run the tests: `uv run pytest` (no network or API key needed; shared fakes live in `tests/conftest.py`)
- Python: 3.12 (`.python-version`, used by `.venv` and Streamlit Cloud; 3.9 no longer deploys there because the
  pip the Cloud installs needs ≥ 3.10). `requires-python` is still `>=3.9` and Ruff targets py39, so avoid 3.10+
  syntax (`X | Y` unions, `match`), use `typing.List` etc. `main` targets Python 3.15 only: code ported from there
  (such as the job importer) must be adapted to this branch's floor, not copied as is.

## Architecture (MVC)

Dependency direction: **views → controller → services → models** (all under `interview/`). Models import
nothing from the other layers; only views import Streamlit (the controller just uses `st.session_state` as a
dict-like store).

- The controller never touches widgets; views pass raw input values in.
- New question type: subclass `QuestionAbstract` and add a branch in `question_view._answer_input()` (it returns a
  reader of the raw answer for the Back/Next callbacks). Types: `QuestionText` (free text) and `QuestionChoice`
  (options, `correct` indices, `multiple` → checkboxes else radio; answer = sorted index list; scored locally by
  `QuestionChoice.score`, partial credit for multiple). Any question may carry a `CodeSnippet` (`snippet`, shown with
  `st.code`) and hidden `reference` points for the evaluator (planted code-review issues).
- LLM prompts live in `prompts/*.md`, not in code.
- Interview settings (start page sliders → `controller.update_settings`, kept on restart): `InterviewSettings` holds
  how many questions about the CV / hard skills / soft skills (0–`MAX_PER_CATEGORY` = 20 each), how many of the hard
  skill questions are code reviews (`code_review_questions` ≤ `hard_questions`, clamped when hard skills go down; they
  don't add to the total) and the `AnswerLength` (super_easy/short/standard/detailed: answer effort, not technical
  difficulty; its `prompt_hint` goes to the generator and the evaluator). `SUPER_EASY` (`is_choice`) makes every
  question a `QuestionChoice`. CV questions only count when a CV was analysed; with 0 questions in total Start is disabled.
- LLM model (start page, `controller.set_model`, start page only, kept on restart): `LlmModel` (value = OpenRouter ID:
  GPT-6 Luna (default), Mistral Large 4, Claude Sonnet 5.5) in `AppState.model`. The controller points every service's
  `connector.model` at it (`_configure_connectors`, on every run and on change), so all LLM calls of an interview use one model.
- Questions: `QuestionGenerator.generate(position, language, profile=, settings=)` makes one LLM call returning a JSON
  object with one list of question objects per `QuestionCategory` (`cv`, `hard`, `code_review`, `soft`; free-text or
  multiple-choice format, see `interviewer_system.md`); questions come back in that order, tagged with their category.
  Malformed questions are dropped (one retry when a category comes back short).
- Optional CV (PDF): `CvAnalyzer` (`pdf_text.extract_pdf_text` locally via `pypdf`, then one LLM call) builds a
  `CandidateProfile` (skills + levels, tech stack, red flags — no questions). The profile goes to the generator,
  which writes the CV questions from it and tailors the others to the candidate.
  CV text, like job pages and typed job descriptions, is untrusted data in prompts. Upload cap: `pdf_text.MAX_MB` = `server.maxUploadSize`.
- CV match (start page): `CvMatcher` makes one LLM call (prompt `cv_matcher_system.md`) and scores 0–100 how well the
  analysed CV fits `controller.match_target()`. That is the position detected from the link (precise), else the typed
  title + typed job description (`Position.description`; precise with one, `CvMatch.approximate` with a "very approximate"
  notice without), else nothing: with no title there's nothing to
  compare to. The result and any error are cached under `cv_match_for` (language + position text); a new CV or a
  language switch resets them.
- Answers: `AnswerEvaluator` (prompt `answer_evaluator_system.md`) makes one LLM call per answer, in parallel, after the
  last question (stage `EVALUATING`, behind the loading overlay). Criteria: relevance, correctness, depth (relative to
  the chosen answer length). It returns a 0–10 score, an explanation, `Mistake`s (wrong/correct) and an expected answer
  for weak ones. CV and soft-skill questions (`QuestionAbstract.category`) are judged for technical correctness and HR
  plausibility; code reviews get the code and the planted issues. `QuestionChoice` answers get no LLM call (verdict +
  the explanation written with the question; the correct options as the expected answer). The answer `test` gets a random score
  with no LLM call. A failed evaluation has `score=None` and is left out of `InterviewResult.total`/`max_total` (10 per
  evaluated answer). The score card's bands are percentages of that maximum.
- Summary (results page): `InterviewSummarizer` (prompt `interview_summary_system.md`) makes one LLM call over all
  evaluated answers (question, answer, score, explanation, mistakes; the answer `test` and failed evaluations are left
  out) plus the position and the CV profile. It returns an `InterviewSummary`: overview, strengths, recurring problems
  with practical advice (`Advice`), the CV compared with the position and what would improve the fit (only with a CV),
  and other positions when the background clearly points elsewhere. `evaluate_answers` sets `summary_pending`; the
  results view shows the scores, then runs `controller.summarize()` behind the loading overlay. A failure
  (`SummaryError`) leaves the scores and shows a warning with a retry button (`retry_summary`).
- Results PDF: `controller.result_pdf()` → `services/result_pdf.build_result_pdf` (local `fpdf2`, no LLM call): the
  scores, the summary and every question/answer/evaluation in the app language. Fonts are bundled
  (`interview/assets/fonts`, DejaVu: Latin + Cyrillic); all text is written as plain text.
- Spending limits (`services/usage_guard.py`, see README): `app.py` builds a `UsageGuard` for the visitor
  (`st.context.ip_address`, stored only as a salted hash; no IP = one shared "unknown" budget) on a shared store
  (`usage_store.py`: `SqliteUsageStore`, a local SQLite file at `USAGE_DB_PATH`, schema created on first use; every
  write one `BEGIN IMMEDIATE` transaction on its own connection, so thread-safe and atomic; expired rows ignored and
  purged; any database error → `UsageUnavailableError`, never a fallback to memory. `MemoryUsageStore` is for tests
  only). The controller puts it on every connector
  (`connector.usage`): `complete()` calls `reserve(connector.max_cost(system, user, max_tokens))` before each request
  (the prompt at 2 characters per token + 100, plus the full `max_tokens`, at `LlmModel.price`, which is also sent as
  `provider.max_price`; unknown models use the dearest price; the prompt part is an estimate, never describe the
  reservation as a guaranteed maximum), which atomically adds it to the visitor's and the
  app-wide total or refuses if either would exceed its limit: `store.add_within`, one SQLite
  transaction) and `settle(reservation, cost=…/error=…)` after it, which replaces the reservation with the actual
  `usage.cost` on the counters it was charged to (`Reservation.keys`, so a request over 00:00 UTC is settled on the
  old day) in one atomic step (`store.adjust`, never below 0). 4xx refusals are free; a missing cost or an unknown
  outcome keeps the reservation, at least `UNKNOWN_COST_USD`. Never split these into separate per-key updates or
  settle on today's keys. `check()` only tells whether anything can still run. Every service passes its own
  `MAX_TOKENS` to `complete()` (the generator `QuestionGenerator.max_tokens(questions)`), the same budgets as `main`;
  `DEFAULT_MAX_TOKENS` applies otherwise. The client has `timeout=TIMEOUT` (`LLM_TIMEOUT_SECONDS`, 90) and
  `max_retries=0`: SDK retries would send one request several times under a single reservation; keep them off (the
  services retry themselves, each with its own reservation). `AnswerEvaluator.evaluate_all` schedules the parallel evaluations itself:
  a request refused by `reserve()` (`BudgetExceededError`/`ServiceBudgetExceededError`, never sent) is queued again
  while another evaluation is running or has settled since it started, with concurrency reduced to what is in flight;
  otherwise (or after `MAX_DEFERRALS`/`MAX_WAIT`) the refusal is final and `EvaluationRefusedError` carries the
  evaluations made so far (the controller keeps them; refused answers read `evaluation.refused`). A resumed answer
  keeps its remaining attempts, so nothing is sent more than `ATTEMPTS` times. Don't swallow those two errors as a
  failed evaluation, and never wait when nothing is in flight. Changing a model means checking its OpenRouter price and updating
  `LlmModel.price` with it (never raise it silently: it bounds both routing and the reservation). Totals are per UTC day. Each slow
  controller step runs in `_ai_operation(step)` (per-visitor lock → `BusyError` for another tab). Streamlit's fast
  reruns start a new run of a session while the old one is still in its request (link typed, then Fetch clicked), so:
  a run asking for a step its session is already running joins it (`RunningSteps`: no second call, it waits for that
  result, behind the step's own overlay); a different step takes the visitor lock over from its own session. Never
  refuse a session's own reruns or make them wait for a *different* step. Pending flags stay set until the step ends,
  and the controller keeps a plain reference to the `AppState` (`_state`): a replaced run raises `StopException` on
  every `st.session_state` access but must still store its result. Services must re-raise `UsageLimitError`
  instead of wrapping it; the controller shows it in the step's error field and, for limit refusals, the limit panel
  (`views/components/usage_panel.py`: access code → `submit_access_code`, which retries the refused steps).
  The access code comes only from the `ACCESS_CODE` secret/env var — never put the real one in code or tests.
- Legal and privacy (every screen, `views/components/legal.py`): `ai_notice` at the top (educational AI demo, AI can be
  wrong, not a professional assessment; Art. 50 AI Act) and `footer` at the bottom (author link to the portfolio lozhkin.dev, Impressum on lozhkin.dev — never copy
  the postal address here —, privacy notice, "Clear my data" → `controller.clear_session()` plus widget state).
  The privacy notice is `?page=privacy&lang=de|en` and the terms of use (free study project, as is, liability) are
  `?page=terms` (`views/privacy_view.py`, texts in `legal/<page>_<de|en>.md`, German binding). The privacy text describes this deployment's hosting and data flows: each branch (`main` = VPS,
  `streamlit-cloud` = Community Cloud) has its own text — keep it true when infrastructure, models or data flows change.
- No page may be indexed by search engines: `app.py` calls `legal.noindex()` (robots meta tag via `st.html`) before
  anything else, the privacy page included; on `main` the Docker image also has it in Streamlit's `index.html` and
  nginx sends `X-Robots-Tag`. Don't add a `robots.txt` block (crawlers would no longer see the tag).
- CV consent: the uploader is disabled until the candidate ticks `cv_consent_checkbox` (`AppState.cv_consent`, after
  the notice that the CV text goes via OpenRouter to the model provider); unticking calls `set_cv_consent(False)`,
  which drops their CV, profile and match (a running analysis is discarded). The controller enforces it too:
  `submit_cv` and `analyze_cv` refuse a real CV without `cv_consent` (tests set it with `set_cv_consent(True)`
  before uploading). The consent is only about the CV:
  everything else works without it. `use_demo_cv()` analyses the fictional `interview/assets/demo_cv.pdf`
  (`cv_demo`, no consent needed). Error messages shown to users never contain exception details (`{detail}` params
  stay internal; `client.showErrorDetails = "none"`).
- Job links: `JobUrl.parse` accepts only a link to ONE posting on the platforms in `JOB_BOARDS` (Greenhouse, Lever,
  Ashby; exact host names, per-platform path/id patterns; the canonical link is rebuilt from the ids). Anything else
  raises `UnsupportedJobBoardError`. Only add platforms whose terms allow automated retrieval of a posting (LinkedIn,
  Indeed, StepStone and the Arbeitsagentur forbid it).
  `WebPageFetcher` is not a general fetcher: it only requests URLs it builds itself on `FETCH_HOSTS` (Greenhouse and
  Lever APIs, Ashby posting pages), resolves once and requires every address to be public, connects to that IP
  with `sni_hostname` (TLS still verified), follows no redirects except checked ones on the same host, ignores proxy
  env vars, caps time and size and is rate limited (`FetchLimiter`). Every failure is `error.import_unavailable`
  (the reason only in `detail`). Never add a fallback that fetches arbitrary URLs, and keep the allowlist in code.

## Conventions

- Secrets: `OPENROUTER_API_KEY`, `ACCESS_CODE`, `USAGE_HASH_SALT` live in `.env` locally
  (git-ignored, loaded by `openrouter.py`) and in the app's Secrets on Community Cloud (root-level secrets become env
  vars). Never print or commit them.
- The OpenRouter Claude Code plugin (`openrouter@openrouter`) is enabled in `.claude/settings.json`;
  use its skills (e.g. `openrouter-models`) to look up model IDs/pricing before changing models.

## Secrets, documents and publication

- Checks: `uv run --frozen ruff check .`, `uv run --frozen ruff format --check .`, `uv run --frozen pytest -q`,
  `uv run pre-commit run --all-files` and `gitleaks git --redact --log-opts="--all" .`; report exact outcomes.
- Gitleaks 8.30.1 is a permanent check: the `gitleaks-system` pre-commit hook scans staged changes and
  `.github/workflows/secret-scan.yml` scans the full history of all refs on every push and pull request (read-only
  token, no secrets, no deployment). Keep hook rev, workflow checksum and docs on the same version. Always `--redact`;
  never print or commit secret values or scan reports; no allowlist or `.gitleaks.toml` exception without a written
  justification, and never suppress a genuine finding. A leaked credential must be rotated (only by the owner); a
  history rewrite does not revoke it. `.env.example` holds placeholders only.
- User-provided documents (CVs, postings, answers) stay in memory: never commit, log or store them, and never use real
  ones in tests. The fictional demo CV is the only tracked PDF.
- Commit only original work and redistributable third-party material with its notice (DejaVu license). Never add
  course or assignment texts, screenshots, externally hosted course assets or other proprietary material; the
  repository must be understandable without any external learning platform.
- The project's own material is proprietary (`LICENSE`: Copyright (c) 2026 Kostiantyn Lozhkin, all rights reserved;
  portfolio review and professional evaluation only). Never add an open-source license, SPDX identifier, license badge
  or wording that grants reuse rights, and keep `pyproject.toml` (`license = "LicenseRef-Proprietary"`, `license-
  files`, `Private :: Do Not Upload`) and the README's License section consistent with it. Keep third-party notices
  (DejaVu) and statutory and GitHub Terms of Service rights intact. Changes to the license terms are the owner's
  decision.
- Publishing, remote history rewrites, force-pushes and deployments need explicit owner approval. A push to this
  branch redeploys Community Cloud.
- Renovate reads its configuration from `main`; this branch's `renovate.json` is merged in for it and blocks Python
  interpreter upgrades (Community Cloud runs 3.12). Never enable automerge; a Gitleaks update needs the workflow
  checksum updated by hand. Run `uv lock --check` and the full checks after any dependency change.
- This branch and `main` (VPS) are independent deployments (Python version, dependencies, SQLite vs MariaDB, models,
  configuration, privacy text, analytics). Never merge or synchronize them; port a shared change only on request and
  adapt it to this branch.

## Testing

- Controller logic: instantiate `InterviewController({}, generator=<fake with .generate(position, language,
  profile=None, settings=None)>)` (fakes for generator, evaluator, detector, CV analyzer and CV matcher in `tests/conftest.py`) — plain dict store, no
  Streamlit or network needed. `make_pdf(text)` in conftest builds a tiny text PDF for CV tests.
- Spending: `tests/test_usage.py` uses a fixed `Clock`, `threading.Barrier` for parallel reservations, and its `store`
  fixture runs the guard tests on both `MemoryUsageStore` and a real `SqliteUsageStore` in `tmp_path`. SQLite-only
  tests cover schema creation, separate connections racing on one file, rollback (a trigger fails the second write),
  a locked or unusable database, expiry cleanup and that no IP or content reaches the file. `conftest.py` points
  `USAGE_DB_PATH` at a throwaway file; tests must never open the real database.

## Language

- The app language (`AppState.language`, a `Language`) drives the UI texts and everything sent to and produced by
  the LLM. Job-posting details are translated into it at detection time; prompt files take it via a `{language}`
  placeholder (`render_prompt`). Never let a prompt mix languages, and never hard-code English.
- It can only change on the start page (`controller.can_change_language`); questions are generated in it.
- UI texts live in `locales/<code>.json` (all four files must have the same keys and placeholders). Views use
  `controller.t(key, **params)`; code below the views that produces user-facing text without knowing the language
  (errors, validation) returns an `interview.i18n.Message` instead of a string, translated by the view.
- The Russian option uses the white-blue-white opposition flag, not the state flag — keep it that way.
- A posting's language is judged from the job description text only — job boards (e.g. LinkedIn) often wrap a
  posting in a UI of a different language, so the site/HTML language is not a signal.
- A CV may be in any language; its profile and questions are produced in the app language, and a language switch
  re-analyses it (like a detected position).
- UI flows: `streamlit.testing.v1.AppTest.from_file("app.py")`, patching
  `interview.services.openrouter.OpenRouterConnector.complete` to return a JSON array of questions.
  State is at `at.session_state.app_state`. AppTest can't drive `st.file_uploader`: set `cv_name`/`cv_data`/`cv_pending`
  in the state and run (see `tests/test_app.py`).
