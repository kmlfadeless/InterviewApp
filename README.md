# AI Interview

**Practise a job interview with an AI interviewer, get every answer scored and leave with concrete advice.**

An educational AI engineering project developed to explore LLM-powered interview preparation. You talk to an AI:
its questions, scores and advice can be wrong, and they are not a professional assessment of your skills.

| Version | URL | Branch |
| --- | --- | --- |
| Self-hosted (this branch) | https://interview.lozhkin.dev | `main` |
| Streamlit Community Cloud | https://interview-kml.streamlit.app | `streamlit-cloud` |

## What it does

1. **Describe the job**: paste a link to a single Greenhouse, Lever or Ashby posting (the title and details are
   imported and translated), or type a title and, optionally, the job description. Without a title the interview is
   general.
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

## Technology stack

- Python 3.15 (`.python-version`, `requires-python`, Ruff's target, the Docker images and CI all agree),
  dependencies locked with [uv](https://docs.astral.sh/uv/) (`uv.lock`).
- [Streamlit](https://streamlit.io) for the UI, the OpenAI Python SDK pointed at [OpenRouter](https://openrouter.ai)
  for the models, `httpx` for job posting imports, `pypdf` to read CVs and `fpdf2` with bundled DejaVu fonts for the
  results PDF.
- MariaDB (`pymysql`) for the spending counters in production, an in-memory store otherwise.
- Docker (non-root, read-only image), GitHub Actions, GHCR; Ruff, pytest with Streamlit AppTest, pre-commit and
  Gitleaks for checks.

## Cost control

A public demo with a paid API needs hard limits. Every request:

- takes one of a fixed number of slots per container (`LLM_MAX_CONCURRENT_REQUESTS`), has a timeout and no hidden retries;
- has a `max_tokens` cap per step and a `provider.max_price` cap at the model's list price, so its output cost has a
  hard maximum; its prompt is estimated generously (2 characters per token), which is an estimate, not a guaranteed
  maximum (a request that costs more than reserved is charged the difference afterwards);
- **reserves** that estimated maximum atomically against two daily budgets before it is sent, and is settled to the
  actual `usage.cost` afterwards, in one transaction for both budgets and always on the UTC day the reservation was
  charged to (a request running over midnight doesn't hand out budget on the new day):
  - per visitor: $0.10/day, or $1.00/day after entering the access code;
  - the whole app: $1.00/day, which no access code can lift.

Answers are evaluated in parallel (up to 4), and their reservations can block each other although the actual cost is
far lower. An evaluation refused only because others are still in flight is not counted as failed: it was never sent,
so it waits until another evaluation has settled and is then tried again, with fewer in parallel. Only when nothing is
left to wait for (or after 3 minutes) is the refusal final; the answers evaluated so far are kept, the others are
marked "not evaluated: spending limit" and can be sent again after an access code. No answer is sent more often than
its normal one retry.

The counters live in MariaDB (short transactions with exclusive row locks, survive restarts). Visitors are stored only as
a daily-rotating salted HMAC of their IP; counters expire after two days. When a budget is used up the app says so and,
where it helps, offers the access-code field. The OpenRouter key's own credit limit is the last safeguard.

Before any of that, a session must pass a bot check: the start page shows the
[Cloudflare Turnstile](https://developers.cloudflare.com/turnstile/) widget (`views/components/turnstile.py`, a
Streamlit v2 component), and its single-use token is redeemed on the server at Siteverify
(`services/turnstile.py`). The session counts as human only if Siteverify reports success, the app's action
(`interview`) and an expected hostname; Start stays disabled until then and the controller refuses every AI step
(`HumanCheckRequiredError`), so link import, CV analysis and matching wait too and run by themselves afterwards.
Siteverify errors fail closed; after 3 failed tokens the session must reload. The check is on only when
`TURNSTILE_SECRET_KEY` is set.

## Privacy and safety

- An AI notice on every screen; a footer with the author link, the [Impressum](https://lozhkin.dev/legal-notice/),
  the privacy notice (`?page=privacy`) and the terms of use (`?page=terms`; both German binding, English translation)
  and a **Clear my data** button.
- Bot check (Cloudflare Turnstile, see "Cost control"): the only third-party script; Cloudflare receives the
  visitor's IP and browser signals, the server sends it only the token and the IP. Described in the privacy notice.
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
stdin (`TURNSTILE_SECRET_KEY` only when that repository secret exists, because the server's deploy command
accepts only the keys it knows) → the server pulls by digest, starts it with `docker compose up --wait` and rolls back if it doesn't become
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

Settings come from environment variables or a git-ignored `.env` (`KEY=value` lines; copy `.env.example`, which
lists them all with placeholders):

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
# TURNSTILE_SECRET_KEY=           # bot check on (production); empty = off
# TURNSTILE_SITE_KEY=0x4AAAAAAG-Ltye79cOAMHyh  # the production widget (public)
# TURNSTILE_HOSTNAMES=interview.lozhkin.dev     # comma-separated hostnames Siteverify must report
# USAGE_DB_HOST= USAGE_DB_PORT=3306 USAGE_DB_NAME=interview_app USAGE_DB_USER=interview_app USAGE_DB_PASSWORD=
```

Without `USAGE_DB_HOST` the counters live in memory and reset on restart, which is fine locally. Leave
`TURNSTILE_SECRET_KEY` empty locally: the production widget only works on its own hostname, and Cloudflare's
[test keys](https://developers.cloudflare.com/turnstile/troubleshooting/testing/) answer with the hostname
`example.com` and without an action, so the server rejects them by design.

## Development checks

```sh
uv sync --locked                  # locked dependencies, including the dev tools
uv run pre-commit install         # once per checkout: Ruff, file checks and Gitleaks before every commit
uv run pre-commit run --all-files
uv run --frozen ruff check .
uv run --frozen ruff format --check .
uv run --frozen pytest -q         # no network, API key or database needed
make check                        # the same lint, format and test checks in Linux (Docker)
```

`tests/test_usage_mariadb.py` checks the spending counters under real concurrency. It is skipped unless
`TEST_MARIADB_PORT` names the port of a throwaway MariaDB on this machine (root password `localtest`); each test
creates and drops its own database. Run it after changing `usage_store.py` or before a MariaDB upgrade
(the server runs 12.3):

```sh
docker run -d --rm --name usage-test -e MARIADB_ROOT_PASSWORD=localtest -p 127.0.0.1:33306:3306 mariadb:12.3
TEST_MARIADB_PORT=33306 uv run --frozen pytest -q tests/test_usage_mariadb.py
docker stop usage-test
```

Ruff lints and formats Python (120 characters, target Python 3.15, so it also enforces current syntax); other hooks
validate JSON, YAML and TOML. Tests use fakes (`tests/conftest.py`), a mocked OpenRouter connector, the
fictional demo CV and synthetic PDFs: they never call a paid API or a job board, nor a database
unless `TEST_MARIADB_PORT` is set.

## Secret scanning

[Gitleaks](https://github.com/gitleaks/gitleaks) (open-source CLI, version 8.30.1) runs in three places, always with
findings redacted:

- **Before every commit**: the `gitleaks-system` pre-commit hook scans the staged changes. It needs `gitleaks` 8.30.1
  on the `PATH` (for example `winget install Gitleaks.Gitleaks --version 8.30.1`, `brew install gitleaks` or the
  checksum-verified binary from the [release page](https://github.com/gitleaks/gitleaks/releases/tag/v8.30.1)); the
  commit fails if it is missing.
- **In CI**: `.github/workflows/secret-scan.yml` scans the complete history of all branches and tags on every push and
  pull request. It uses no secrets, builds and deploys nothing and has a read-only token.
- **On demand**: `make secrets` runs the same full-history scan in the pinned Gitleaks container (needs a normal
  clone, not a `git worktree` checkout), or run `gitleaks git --redact --log-opts="--all" .` directly.

There is no `.gitleaks.toml` and no allowlist: the default rules apply. An exception must be added to a
`.gitleaks.toml` with a comment explaining why the match is not a secret. Never write a report with unredacted values
or commit a scan report (`gitleaks-report*` and `*.sarif` are ignored). If a real credential is ever found, rotate it
first: rewriting Git history does not make a leaked secret safe again.

## Dependency updates

[Renovate](https://docs.renovatebot.com) keeps dependencies current with pull requests; nothing is merged
automatically, and every PR runs CI and needs a review (a merge to `main` deploys). `renovate.json` on `main` is the
configuration Renovate reads; it covers both branches and merges the `streamlit-cloud` branch's own `renovate.json`
in for that branch.

- **Covered:** Python dependencies in `pyproject.toml` and `uv.lock` (plus a weekly lock refresh), the Docker images
  in `Dockerfile` and `compose.yaml`, the devcontainer image, GitHub Actions (pinned to commit digests), uv in the
  deploy workflow, and Gitleaks in the pre-commit hook, the secret-scan workflow and the `make secrets` container.
- **Grouped:** app libraries, dev tools, GitHub Actions, uv everywhere, Gitleaks everywhere, Python base image patches.
  Every major update is a separate PR that waits for approval in the dependency dashboard.
- **By hand:** a new Python minor version needs `.python-version`, `requires-python`, Ruff's target and the
  Dockerfile's `site-packages` path changed together, so it is only raised on approval. A Gitleaks update needs the
  workflow's `GITLEAKS_SHA256` from the release's checksums file (the PR says so; the scan fails until then).
- Renovate has to be enabled for the repository (the Renovate GitHub app or a self-hosted runner); the configuration
  alone does nothing.

## Known limitations

- The AI can be wrong: questions, scores, the CV match and the advice are generated by language models and are not a
  professional assessment.
- Job postings can only be imported from Greenhouse, Lever and Ashby; for any other site the description has to be
  pasted.
- CVs must be text PDFs up to 5 MB; scanned images without a text layer are rejected (no OCR).
- An interview lives only in the browser session: reloading the page or closing the tab loses it (download the PDF).
- Spending limits rely on per-step token caps and list prices; a provider's actual charge can differ, which is why the
  OpenRouter key also has its own credit limit. Without a database the counters are per process and reset on restart.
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
