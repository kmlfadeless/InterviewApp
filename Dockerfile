# InterviewApp for the self-hosted deployment (interview.lozhkin.dev): built by GitHub Actions, pushed to GHCR and
# run by the infrastructure repository's `interview_app` role (Docker Compose, loopback only, behind nginx).
FROM python:3.15-slim AS build
COPY --from=ghcr.io/astral-sh/uv:0.13.14 /uv /bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY pyproject.toml uv.lock LICENSE ./
RUN uv sync --frozen --no-dev --no-install-project
# No page of the demo may be indexed: put the robots tag into the HTML Streamlit serves (fails the build if not found).
RUN index=/app/.venv/lib/python3.15/site-packages/streamlit/static/index.html \
    && sed -i 's|<head>|<head><meta name="robots" content="noindex, nofollow, noarchive, nosnippet, noimageindex">|' "$index" \
    && grep -q 'name="robots"' "$index"
COPY app.py ./
COPY .streamlit ./.streamlit
COPY interview ./interview
COPY prompts ./prompts
COPY locales ./locales
COPY legal ./legal

FROM python:3.15-slim
RUN useradd --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin app
COPY --from=build /app /app
WORKDIR /app
# HOME on the tmpfs: the root file system is read-only at runtime. Telemetry off, no file watcher, no dev toolbar.
ENV PATH=/app/.venv/bin:$PATH \
    HOME=/tmp \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    STREAMLIT_SERVER_HEADLESS=true \
    STREAMLIT_SERVER_ADDRESS=0.0.0.0 \
    STREAMLIT_SERVER_PORT=8501 \
    STREAMLIT_SERVER_FILE_WATCHER_TYPE=none \
    STREAMLIT_SERVER_RUN_ON_SAVE=false \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false \
    STREAMLIT_CLIENT_TOOLBAR_MODE=viewer
USER 10001:10001
EXPOSE 8501
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4)"]
CMD ["streamlit", "run", "app.py"]
