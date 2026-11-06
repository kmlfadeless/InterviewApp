# AI Interview

A Streamlit interview practice app with optional job posting and CV analysis.

## Run locally

Install Python 3.9 or newer and [uv](https://docs.astral.sh/uv/), then run:

```sh
uv sync --dev
uv run streamlit run app.py
```

Set `OPENROUTER_API_KEY` in a local `.env` file for AI features.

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
