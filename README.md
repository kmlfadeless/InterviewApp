# AI Interview

A Streamlit interview practice app with optional job posting and CV analysis.

## Run locally

Install Python 3.9 or newer and [uv](https://docs.astral.sh/uv/), then run:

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
