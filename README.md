# AI Interview

**Practise a job interview with an AI interviewer, get every answer scored and leave with concrete advice.**

An educational AI engineering project developed to explore LLM-powered interview preparation. You talk to an AI: its questions, scores and advice can be wrong, and they are not a professional
assessment of your skills.

| Version | URL | Branch |
| --- | --- | --- |
| Streamlit Community Cloud (this branch) | https://interview-kml.streamlit.app | `streamlit-cloud` |
| Self-hosted (Docker, MariaDB, ZDR models) | https://interview.lozhkin.dev | `main` |

This branch is deployed automatically by Streamlit Community Cloud. It keeps the Cloud setup (Upstash counters, its
models, job links); the self-hosted version on `main` adds a hardened deployment and stricter data routing. Only
shared changes (legal notices, UI) are ported between them.

## What it does

1. **Describe the job**: paste a link to a job posting (the title and details are extracted and translated) or type a
   title and, optionally, the description.
2. **Add a CV (optional)**: upload a PDF, or try the fictional demo CV. The CV is turned into a skills profile, which
   tailors the questions and gives a 0–100 match score against the position.
3. **Tune the interview**: how many CV, hard-skill (including code reviews of planted bugs) and soft-skill questions,
   the expected answer length (down to "super easy" multiple choice) and one of three models
   (GPT-6 Luna, Mistral Large 4, Claude Sonnet 5.5).
4. **Answer** in English, German, Ukrainian or Russian; everything the AI produces follows the app language.
5. **Get results**: a 0–10 score per answer with mistakes and an expected answer, an overall score, a summary with
   strengths, recurring problems and practical advice, and a PDF of the whole interview.

## Architecture

```
app.py                       entry point: usage guard, routing (legal pages / stages)
interview/
  views/                     Streamlit pages and components (the only layer that imports Streamlit)
  controllers/               InterviewController: state machine over st.session_state, no widgets
  services/                  LLM steps, job-page fetcher (SSRF-guarded), PDF, usage guard
  models/                    plain data classes (questions, settings, results, LLM models)
prompts/*.md                 every LLM prompt, with {language} placeholders
locales/<en|de|uk|ru>.json   UI texts (same keys in all four)
legal/privacy_<de|en>.md     the privacy notice of this deployment
legal/terms_<de|en>.md       the terms of use (free study project, provided as is, liability)
```

MVC with one dependency direction (views → controller → services → models). Every LLM step is a single call through
[OpenRouter](https://openrouter.ai) returning JSON; answers are evaluated in parallel; multiple-choice answers are
scored locally. More detail for contributors: [CLAUDE.md](CLAUDE.md).

## Privacy

- An AI notice on every screen; a footer with the author link, the [Impressum](https://lozhkin.dev/legal-notice/),
  the privacy notice of this version (`?page=privacy`) and the terms of use (`?page=terms`; both German binding,
  English translation) and a **Clear my data** button.
- CV upload needs explicit consent (unticked by default) after a notice that the text goes via OpenRouter to the model
  provider; unticking discards the CV and everything derived from it. A fictional demo CV works without consent.
- CVs, answers, prompts and results live only in the session's memory; only the spending counters (salted IP hashes)
  are stored. Visitors never see exception details.

## Run locally

Install Python 3.12 and [uv](https://docs.astral.sh/uv/), then run:

```sh
uv sync --dev
uv run streamlit run app.py
```

Set `OPENROUTER_API_KEY` in a local `.env` file for AI features.

## Spending limits

Every OpenRouter request counts against a daily budget per visitor IP (reset at 00:00 UTC): $0.10, or $1.00 in
total after entering the access code. An app-wide daily cap applies on top, and the OpenRouter key's own credit limit
(set on openrouter.ai) remains the last safeguard. Locally, put the settings in `.env` (git-ignored, `KEY=value`
lines). On Streamlit Community Cloud `.env` isn't deployed: paste the same keys into app settings → Secrets (TOML,
values in quotes); Streamlit turns root-level secrets into environment variables, so the app reads both the same way.

```toml
OPENROUTER_API_KEY = "..."
ACCESS_CODE = "..."               # never commit it; without it no access code can be entered
USAGE_HASH_SALT = "any long random string"  # visitors are stored as salted IP hashes
UPSTASH_REDIS_REST_URL = "https://<name>.upstash.io"  # free Upstash Redis database, REST API
UPSTASH_REDIS_REST_TOKEN = "..."
# Optional, defaults shown:
# DAILY_LIMIT_USD = "0.10"
# ELEVATED_DAILY_LIMIT_USD = "1.00"
# SERVICE_DAILY_LIMIT_USD = "5.00"
# UNKNOWN_COST_USD = "0.01"       # charged when a request's cost can't be known
```

Without the Upstash settings the counters live in memory: fine for local runs, but they reset on every restart.

## Development checks

Install the Git hooks once per checkout:

```sh
uv run pre-commit install
```

Run every hook or the individual Python checks:

```sh
uv run pre-commit run --all-files
uv run ruff check .
uv run ruff format --check .
uv run pytest
```

Hooks use the tool versions in `uv.lock`. Ruff checks Python errors, unused imports,
import order, Python modernization, and common bug patterns. It also formats Python
with a 120-character target line length. Python 3.9 compatibility is retained;
`Optional` and `Union` annotations remain supported. Other hooks validate JSON,
YAML and TOML, reject merge markers, and normalize whitespace and final newlines.
Lint and formatting hooks can edit files; review and stage their changes before
committing again. Tests run separately so commits stay fast.
