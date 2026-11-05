# CLAUDE.md

## Commands

- Install / sync deps: `uv sync` (add deps with `uv add <pkg>`, never edit `dependencies` by hand)
- Run the app: `uv run streamlit run app.py`
- Run the tests: `uv run pytest` (no network or API key needed; shared fakes live in `tests/conftest.py`)
- Python: 3.9 (`.venv`), so avoid 3.10+ syntax (`X | Y` unions, `match`), use `typing.List` etc.

## Architecture (MVC)

Dependency direction: **views → controller → services → models** (all under `interview/`). Models import
nothing from the other layers; only views import Streamlit (the controller just uses `st.session_state` as a
dict-like store).

- The controller never touches widgets; views pass raw input values in.
- New question type: subclass `QuestionAbstract` and add a branch in `question_view._answer_input()`.
- LLM prompts live in `prompts/*.md`, not in code.
- `WebPageFetcher` blocks private/loopback hosts on every request, including redirects (SSRF guard for pasted
  links) — keep that when changing it.

## Conventions

- Secrets: `OPENROUTER_API_KEY` lives in `.env` (git-ignored), loaded with `python-dotenv`. Never print or commit it.
- The OpenRouter Claude Code plugin (`openrouter@openrouter`) is enabled in `.claude/settings.json`;
  use its skills (e.g. `openrouter-models`) to look up model IDs/pricing before changing models.

## Testing

- Controller logic: instantiate `InterviewController({}, generator=<fake with .count and .generate(position, language)>)` —
  plain dict store, no Streamlit or network needed.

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
- UI flows: `streamlit.testing.v1.AppTest.from_file("app.py")`, patching
  `interview.services.openrouter.OpenRouterConnector.complete` to return a JSON array of questions.
  State is at `at.session_state.app_state`.
