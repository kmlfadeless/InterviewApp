# AI Interview

**Practise a job interview with an AI interviewer, get every answer scored and leave with concrete advice.**

An educational AI engineering project developed to explore LLM-powered interview preparation. You talk to an AI: its questions, scores and advice can be wrong, and they are not a professional
assessment of your skills.

| Version | URL | Branch |
| --- | --- | --- |
| Self-hosted (this branch) | https://interview.lozhkin.dev | `main` |
| Streamlit Community Cloud | https://interview-kml.streamlit.app | `streamlit-cloud` |

## What it does

1. **Describe the job**: type a title (and optionally the job description).
2. **Add a CV (optional)**: upload a PDF, or try the fictional demo CV. The CV is turned into a skills profile, which
   tailors the questions and gives a 0–100 match score against the position.
3. **Tune the interview**: how many CV, hard-skill (including code reviews of planted bugs) and soft-skill questions,
   the expected answer length (down to "super easy" multiple choice) and one of three models.
4. **Answer** in English, German, Ukrainian or Russian; everything the AI produces follows the app language.
5. **Get results**: a 0–10 score per answer with mistakes and an expected answer, an overall score, a summary with
   strengths, recurring problems and practical advice, and a PDF of the whole interview.

## Architecture

```
app.py                       entry point: visitor IP, usage guard, routing (legal pages / stages)
interview/
  views/                     Streamlit pages and components (the only layer that imports Streamlit)
  controllers/               InterviewController: state machine over st.session_state, no widgets
  services/                  LLM steps (generator, evaluator, CV analyser/matcher, summariser), PDF, usage guard
  models/                    plain data classes (questions, settings, results, LLM models)
prompts/*.md                 every LLM prompt, with {language} placeholders
locales/<en|de|uk|ru>.json   UI texts (same keys in all four)
legal/privacy_<de|en>.md     the privacy notice of this deployment
legal/terms_<de|en>.md       the terms of use (free study project, provided as is, liability)
```

MVC with one dependency direction (views → controller → services → models). Every LLM step is a single call through
[OpenRouter](https://openrouter.ai) returning JSON; answers are evaluated in parallel; multiple-choice answers are
scored locally. More detail for contributors: [CLAUDE.md](CLAUDE.md).

**Models** (fast, non-reasoning, all four languages): GPT-6 Luna (default), Mistral Small 4, Claude Haiku 5.5.

## Cost control

A public demo with a paid API needs hard limits. Every request:

- takes one of a fixed number of slots per container (`LLM_MAX_CONCURRENT_REQUESTS`), has a timeout and no hidden retries;
- has a `max_tokens` cap per step and a `provider.max_price` cap at the model's list price, so its worst-case cost is known;
- **reserves** that worst-case cost atomically against two daily budgets before it is sent, and is settled to the
  actual `usage.cost` afterwards:
  - per visitor: $0.10/day, or $1.00/day after entering the access code;
  - the whole app: $1.00/day, which no access code can lift.

The counters live in MariaDB (transactions with `SELECT … FOR UPDATE`, survive restarts). Visitors are stored only as
a daily-rotating salted HMAC of their IP; counters expire after two days. When a budget is used up the app says so and,
where it helps, offers the access-code field. The OpenRouter key's own credit limit is the last safeguard.

## Privacy and safety

- An AI notice on every screen; a footer with the author link, the [Impressum](https://lozhkin.dev/legal-notice/),
  the privacy notice (`?page=privacy`) and the terms of use (`?page=terms`; both German binding, English translation)
  and a **Clear my data** button.
- Analytics (VPS only): Matomo on the server imports page loads and results PDF downloads from the nginx access log
  (no cookies, no tracker; nothing from inside the app). Configured in the infrastructure repository
  (`docs/analytics.md`); the privacy notice describes it.
- CV upload needs explicit consent (unticked by default) after a notice that the text goes via OpenRouter to the model
  provider; unticking discards the CV and everything derived from it. A fictional demo CV works without consent.
- Nothing is stored on disk or in the database except the spending counters: CVs, answers, prompts and results live
  only in the browser session's memory. Logs contain error types only; visitors never see exception details.
- OpenRouter is asked for zero-data-retention endpoints that don't collect data (`zdr`, `data_collection: deny`).
- Job posting import (no general URL fetching): a pasted link is accepted only for one posting on Greenhouse, Lever
  or Ashby, matched by exact host name (`interview/models/job_url.py`). Greenhouse and Lever are imported through
  their public job board APIs, Ashby from the posting page's schema.org JobPosting JSON-LD. Platforms whose terms
  forbid automated retrieval (LinkedIn, Indeed, StepStone, Arbeitsagentur) are not supported; for those, and any
  other site, the visitor pastes the description. The fetcher (`web_page_fetcher.py`) talks
  only to `boards-api.greenhouse.io`, `api.lever.co`, `api.eu.lever.co` and `jobs.ashbyhq.com`: https/443 only, every
  DNS answer must be public and the connection goes to that checked address with TLS verified for the host name
  (no DNS rebinding), redirects only on the same host and checked again, no proxies/cookies/credentials, timeouts,
  size caps, 3 imports at once, 5 per visitor and 30 in total per minute. Imported text is reduced to plain text
  (no scripts, hidden elements or invisible characters) and given to the model as marked, untrusted data.
- Streamlit telemetry is off.

## Deployment (self-hosted)

Push to `main` → GitHub Actions runs ruff and pytest → builds the image (`Dockerfile`, uv, non-root) → pushes it to
GHCR → SSHs to the VPS with a key that can only run one deploy command, passing the image digest and the secrets on
stdin → the server pulls by digest, starts it with `docker compose up --wait` and rolls back if it doesn't become
healthy → the workflow checks the public health endpoint.

On the server (managed by Ansible in a separate infrastructure repository): nginx with Let's Encrypt, WebSockets,
per-client rate limits and an overwritten `X-Real-IP`; the container on loopback only, read-only, all capabilities
dropped, CPU/memory/pid limits, restarted after a reboot; its own database and user in an existing MariaDB, reached over
an internal Docker network, with no public port.

## Run locally

**With Docker Desktop** (nothing else needed; `Makefile` + `compose.yaml`, which production does not use):

| Command | What it does |
| --- | --- |
| `make start` | builds the production image and starts it at http://localhost:8501 (in the background); the source folders are mounted, so saved changes reload the app |
| `make stop` / `make restart` | stops / restarts it (`make restart` also picks up `.env` changes) |
| `make logs` | follows the app output (Ctrl+C to leave) |
| `make test` | only the tests (pytest), in the same Linux container as `make check` |
| `make check` | the CI checks in a Linux container: ruff lint, ruff format, pytest |

Settings come from `.env` (below); without `OPENROUTER_API_KEY` the app starts but the AI features don't work. After
changing dependencies (`uv.lock`), `make start` rebuilds the image.

**With Python 3.15 and [uv](https://docs.astral.sh/uv/):**

```sh
uv sync --dev
uv run streamlit run app.py
```

Settings come from environment variables or a git-ignored `.env` (`KEY=value` lines):

```sh
OPENROUTER_API_KEY=...            # required for the AI features
ACCESS_CODE=...                   # optional; without it no access code can be entered
USAGE_HASH_SALT=...               # any long random string
# Optional, defaults shown:
# DAILY_LIMIT_USD=0.10
# ELEVATED_DAILY_LIMIT_USD=1.00
# SERVICE_DAILY_LIMIT_USD=1.00
# LLM_MAX_CONCURRENT_REQUESTS=8
# LLM_TIMEOUT_SECONDS=90
# OPENROUTER_ZDR=true             # false allows non-ZDR endpoints
# TRUSTED_PROXY_IP_HEADER=        # e.g. X-Real-IP, only behind a proxy that overwrites it
# USAGE_DB_HOST= USAGE_DB_PORT=3306 USAGE_DB_NAME=interview_app USAGE_DB_USER=interview_app USAGE_DB_PASSWORD=
```

Without `USAGE_DB_HOST` the counters live in memory and reset on restart, which is fine locally.

## Development checks

```sh
uv run pre-commit install         # once per checkout
uv run pre-commit run --all-files
uv run ruff check .
uv run ruff format --check .
uv run pytest                     # no network or API key needed
```

Ruff lints and formats Python (120 characters); other hooks validate JSON, YAML and TOML. `requires-python` stays
`>=3.9`, so the code avoids 3.10+ syntax.
