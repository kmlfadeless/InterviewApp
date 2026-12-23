# AI Interview

**Practise a job interview with an AI interviewer, get every answer scored and leave with concrete advice.**

An educational AI engineering project developed to explore LLM-powered interview preparation. You talk to an AI:
its questions, scores and advice can be wrong, and they are not a professional assessment of your skills.

| Version | URL | Branch |
| --- | --- | --- |
| Streamlit Community Cloud (this branch) | https://interview-kml.streamlit.app | `streamlit-cloud` |
| Self-hosted (Docker, MariaDB, ZDR models) | https://interview.lozhkin.dev | `main` |

This branch is deployed automatically by Streamlit Community Cloud. It keeps the Cloud setup (local SQLite counters,
its models); the self-hosted version on `main` adds a hardened deployment and stricter data routing. Only
shared changes (legal notices, UI) are ported between them.

## What it does

1. **Describe the job**: paste a link to a single Greenhouse, Lever or Ashby posting (the title and details are
   imported and translated) or type a title and, optionally, the description. Without a title the interview is
   general.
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
  services/                  LLM steps, job posting importer (allowlisted platforms), PDF, usage guard
  models/                    plain data classes (questions, settings, results, LLM models)
prompts/*.md                 every LLM prompt, with {language} placeholders
locales/<en|de|uk|ru>.json   UI texts (same keys in all four)
legal/privacy_<de|en>.md     the privacy notice of this deployment
legal/terms_<de|en>.md       the terms of use (free study project, provided as is, liability)
```

MVC with one dependency direction (views → controller → services → models). Every LLM step is a single call through
[OpenRouter](https://openrouter.ai) returning JSON; answers are evaluated in parallel; multiple-choice answers are
scored locally. More detail for contributors: [CLAUDE.md](CLAUDE.md).

## Technology stack

- Python 3.12 (`.python-version`, the version Streamlit Community Cloud runs; the code stays compatible with Python 3.9
  syntax), dependencies locked with [uv](https://docs.astral.sh/uv/) (`uv.lock`).
- [Streamlit](https://streamlit.io) for the UI, the OpenAI Python SDK pointed at [OpenRouter](https://openrouter.ai)
  for the models, `httpx` for job pages, `pypdf` to read CVs and `fpdf2` with bundled DejaVu
  fonts for the results PDF.
- SQLite (Python's built-in `sqlite3`) for the spending counters, in a local file.
- Ruff, pytest with Streamlit AppTest, pre-commit and Gitleaks for checks.

## Deployment (Streamlit Community Cloud)

Streamlit Community Cloud watches this branch and redeploys it on every push; there is no deployment workflow. The
app's settings and keys are entered in the Community Cloud app settings (Secrets), never in the repository. The only
GitHub Actions workflow on this branch is the secret scan, which deploys nothing.

## Job posting import

There is no general URL fetching. A pasted link is accepted only for one posting on Greenhouse, Lever or Ashby,
matched by exact host name and per-platform path and id patterns (`interview/models/job_url.py`); the canonical link is
rebuilt from the validated ids. Greenhouse and Lever are imported through their public job board APIs, Ashby from the
posting page's schema.org JobPosting JSON-LD. Platforms whose terms forbid automated retrieval (LinkedIn, Indeed,
StepStone, Arbeitsagentur) are not supported. The fetcher (`interview/services/web_page_fetcher.py`) talks only to
`boards-api.greenhouse.io`, `api.lever.co`, `api.eu.lever.co` and `jobs.ashbyhq.com`: https/443 only, every DNS answer
must be public and the connection goes to that checked address with TLS verified for the host name (no DNS
rebinding), redirects only on the same host and checked again, no proxies from the environment, cookies or
credentials, an honest User-Agent, timeouts, size caps, 3 imports at once, 5 per visitor and 30 in total per minute,
and no import once the visitor's budget is used up. Imported text is reduced to plain text (no scripts, hidden elements
or invisible characters) and given to the model as marked, untrusted data. This is the same importer as on `main`.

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

Copy `.env.example` to `.env` (git-ignored) and set `OPENROUTER_API_KEY` for the AI features.

## Spending limits

Every OpenRouter request counts against a daily budget per visitor IP (reset at 00:00 UTC): $0.10, or $1.00 in
total after entering the access code. An app-wide daily cap applies on top, and the OpenRouter key's own credit limit
(set on openrouter.ai) remains the last safeguard.

Every reply is capped by a per-step output limit (questions: 1,000 + 400 tokens per question, at most 16,000;
evaluation of one answer: 1,500; summary: 3,000; CV analysis: 2,000; CV match: 800; job posting: 2,000), and
OpenRouter may only route to endpoints no dearer than the chosen model's standard price (USD per million input /
output tokens: GPT-6 Luna 0.10 / 0.50, Mistral Large 4 0.70 / 2.10, Claude Sonnet 5.5 2.00 / 10.00). Before each
request the app reserves its estimated maximum cost (a generous prompt estimate of 2 characters per token plus the
full output limit, at that price) against the visitor's and the app-wide budget in one atomic step: a request that would take either over its limit is refused before it is sent, so
parallel requests (several answers evaluated at once, several tabs) can't be admitted past it together. After the reply the
actual cost replaces the reservation, again in one atomic step on both totals, and always on the day the reservation
was made: a request that runs over 00:00 UTC neither leaves the old day overcharged nor gives the new day credit. A
request refused by OpenRouter (4xx) is free; after a timeout, a lost connection, a server error or a reply without a
cost the reservation stays charged (at least `UNKNOWN_COST_USD`).

The output part of the reservation is a true maximum; the prompt part is an estimate, not a guaranteed maximum,
because the provider's tokenizer decides the real count. If a request costs more than reserved, the difference is
charged afterwards and the next request is refused once the budget is used up.

Answers are evaluated in parallel, and their reservations can block each other although the actual cost is far
lower. An evaluation refused only because others are still in flight is not counted as failed: it was never sent,
so it waits until another evaluation has settled and is then tried again, with fewer in parallel. Only when nothing
is left to wait for (or after 3 minutes) is the refusal final; the answers evaluated so far are kept, the others
are marked "not evaluated: spending limit" and can be sent again after an access code. No answer is sent more often
than its normal one retry. The OpenAI SDK's own automatic retries are off, so each reservation covers exactly one
request; a step's single retry makes a new reservation.

The reservation is close to a worst case, so with the dearest model it is large: with Claude Sonnet 5.5 one answer evaluation
reserves about $0.025, six evaluated in parallel about $0.15, and the worst cases of a default interview add up to
about $0.35 (GPT-6 Luna: $0.017, Mistral Large 4: $0.09). Under the default $0.10 visitor budget a Claude interview
evaluates fewer answers at a time and can still be refused at the limit while less has actually been spent (the
access code or a higher `DAILY_LIMIT_USD` lets it through). The reservations are released as soon as each reply's actual cost is known.

Locally, put the settings in `.env` (git-ignored, `KEY=value`
lines). On Streamlit Community Cloud `.env` isn't deployed: paste the same keys into app settings → Secrets (TOML,
values in quotes); Streamlit turns root-level secrets into environment variables, so the app reads both the same way.

```toml
OPENROUTER_API_KEY = "..."
ACCESS_CODE = "..."               # never commit it; without it no access code can be entered
USAGE_HASH_SALT = "any long random string"  # visitors are stored as salted IP hashes
# Optional, defaults shown:
# DAILY_LIMIT_USD = "0.10"
# ELEVATED_DAILY_LIMIT_USD = "1.00"
# SERVICE_DAILY_LIMIT_USD = "5.00"
# UNKNOWN_COST_USD = "0.01"       # charged at least when a request's cost can't be known
# LLM_TIMEOUT_SECONDS = "90"      # per OpenRouter request; the SDK never retries on its own
# USAGE_DB_PATH = "/path/usage.sqlite3"  # default: interviewapp/usage.sqlite3 in the temporary directory
```

The counters live in a local SQLite database (Python's built-in `sqlite3`), created with its schema on first use. Each
reservation and each settlement is one SQLite transaction over both totals (`BEGIN IMMEDIATE`: one writer at a time,
also across processes), so parallel requests can't be admitted past a limit together; each operation has its own
connection, so the parallel evaluations are thread-safe. Rows hold only day-keyed totals, access-code attempts and lock
tokens under a salted HMAC of the visitor's IP (no IP, no interview content, no CV) and expire at the end of their UTC
day plus an hour; expired rows are ignored at once and deleted regularly. Any database error refuses requests rather
than counting wrongly (fail closed). Streamlit Community Cloud may reset local storage on a restart or redeploy: the
day's counters then start again from zero, which is accepted; the OpenRouter key's own credit limit remains the last
safeguard. SQLite files are ignored by Git.

## Development checks

Install the locked dependencies and the Git hooks once per checkout:

```sh
uv sync --locked
uv run pre-commit install
```

Run every hook or the individual Python checks:

```sh
uv run pre-commit run --all-files
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest -q
```

Hooks use the tool versions in `uv.lock`. Ruff checks Python errors, unused imports,
import order, Python modernization, and common bug patterns. It also formats Python
with a 120-character target line length. Python 3.9 compatibility is retained;
`Optional` and `Union` annotations remain supported. Other hooks validate JSON,
YAML and TOML, reject merge markers, and normalize whitespace and final newlines.
Lint and formatting hooks can edit files; review and stage their changes before
committing again. Tests run separately so commits stay fast. They use fakes
(`tests/conftest.py`), a mocked OpenRouter connector and synthetic PDFs, and never call
a paid API or a job site. The spending tests run against a real SQLite file per test
(and the app's store points at a throwaway file): parallel reservations from separate
connections, settlements, access-code attempts, rollback of a write that fails halfway,
a locked or unusable database, expiry and cleanup.

Without those two variables the tests are skipped.

## Secret scanning

[Gitleaks](https://github.com/gitleaks/gitleaks) (open-source CLI, version 8.30.1) runs with findings redacted:

- **Before every commit**: the `gitleaks-system` pre-commit hook scans the staged changes. It needs `gitleaks` 8.30.1
  on the `PATH` (for example `winget install Gitleaks.Gitleaks --version 8.30.1`, `brew install gitleaks` or the
  checksum-verified binary from the [release page](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1)); the
  commit fails if it is missing.
- **In CI**: `.github/workflows/secret-scan.yml` scans the complete history of all branches and tags on every push and
  pull request. It uses no secrets, deploys nothing and has a read-only token.
- **On demand**: `gitleaks git --redact --log-opts="--all" .`

There is no `.gitleaks.toml` and no allowlist: the default rules apply. An exception must be added to a
`.gitleaks.toml` with a comment explaining why the match is not a secret. Never commit a scan report
(`gitleaks-report*` and `*.sarif` are ignored). If a real credential is ever found, rotate it first: rewriting Git
history does not make a leaked secret safe again.

## Dependency updates

[Renovate](https://docs.renovatebot.com) opens pull requests for dependency updates; nothing is merged automatically
(a merge to this branch redeploys Community Cloud). Renovate reads its configuration from the default branch
(`main`), which lists this branch and merges this branch's `renovate.json` in. It covers `pyproject.toml` and
`uv.lock` (plus a weekly lock refresh), GitHub Actions, the devcontainer image and Gitleaks (hook and workflow; a
Gitleaks update needs the workflow's `GITLEAKS_SHA256` updated by hand). Related updates are grouped, every major
update is a separate PR awaiting approval, and this branch's override keeps it on Python 3.12: no interpreter upgrades
are proposed for `.python-version` or the devcontainer.

## Known limitations

- The AI can be wrong: questions, scores, the CV match and the advice are generated by language models and are not a
  professional assessment.
- Job postings can only be imported from Greenhouse, Lever and Ashby; for any other site the description has to be
  pasted.
- CVs must be text PDFs up to 5 MB; scanned images without a text layer are rejected (no OCR).
- An interview lives only in the browser session: reloading the page or closing the tab loses it (download the PDF).
- The spending reservation is an estimated maximum (full output limit at the model's maximum price plus an estimated
  prompt), so with Claude Sonnet 5.5 the default $0.10 visitor budget may not be enough for a whole interview even
  when the actual cost is lower (see "Spending limits"). The prompt part is an estimate, not a guaranteed maximum. A reply cut off at its output limit is handled like any unusable reply. A request whose cost
  cannot be known keeps its reservation, at least `UNKNOWN_COST_USD`; the OpenRouter key's own credit limit is the last
  safeguard. Model prices are fixed in `LlmModel` and must be updated together with the models.
- The spending counters are in a local SQLite file, which Streamlit Community Cloud may reset on a restart or
  redeploy; the day's counters then start again from zero.
- Visitors are told apart by IP address, so people behind one network share a budget.

## License

Copyright (c) 2026 Kostiantyn Lozhkin. All rights reserved. This is proprietary, source-available code, not open
source: see [`LICENSE`](LICENSE). The source code is available for portfolio review and professional evaluation
only; any reuse, modification, redistribution, deployment, or commercial or non-commercial use requires prior written
permission (contact: kostiantyn@lozhkin.dev). Statutory exceptions and the rights the GitHub Terms of Service give
GitHub users are not affected.

Bundled third-party material keeps its own terms: the DejaVu fonts in `interview/assets/fonts` are distributed under
the license in [`LICENSE-DejaVu.txt`](interview/assets/fonts/LICENSE-DejaVu.txt), and the Python dependencies in
`uv.lock` under their own licenses. The demo CV is fictional and was made for this project.
