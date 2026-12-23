"""AI Interview — Streamlit entry point (`uv run streamlit run app.py`).

Wires the MVC pieces together: builds the controller on top of `st.session_state`
and renders the view for the current stage.
"""

import ipaddress
import os

import streamlit as st

from interview.controllers import InterviewController, Stage
from interview.services.turnstile import TurnstileConfig, TurnstileVerifier
from interview.services.usage_guard import UsageGuard, UsageLimits
from interview.services.usage_store import default_usage_store
from interview.views import evaluating_view, loading_view, privacy_view, question_view, results_view, start_view
from interview.views.components import GLOBAL_CSS
from interview.views.components.legal import LEGAL_PAGES, ai_notice, footer, noindex

VIEWS = {
    Stage.START: start_view.render,
    Stage.LOADING: loading_view.render,
    Stage.QUESTION: question_view.render,
    Stage.EVALUATING: evaluating_view.render,
    Stage.RESULTS: results_view.render,
}

st.set_page_config(page_title="AI Interview", page_icon="💼", layout="centered")
st.html(GLOBAL_CSS)
noindex()

# The privacy notice and the terms of use are their own pages (linked from every screen, open in a new tab): no AI,
# no session data.
if st.query_params.get("page") in LEGAL_PAGES:
    privacy_view.render(st.query_params.get("lang", "en"), st.query_params["page"])
    st.stop()


@st.cache_resource
def usage_store():
    """One store per server process, shared by all sessions (MariaDB when configured, see usage_store.py)."""
    return default_usage_store()


def visitor_ip() -> str | None:
    """The visitor's IP. Behind the server's nginx (the only way to reach the container) the TCP peer is the proxy, so
    `TRUSTED_PROXY_IP_HEADER` names the header nginx always overwrites with the real client address (X-Real-IP).
    Never set it where clients can reach Streamlit directly: they could then choose their own budget."""
    header = os.getenv("TRUSTED_PROXY_IP_HEADER")
    if header:
        value = (st.context.headers.get(header) or "").split(",")[0].strip()
        try:
            return str(ipaddress.ip_address(value))
        except ValueError:
            return None  # header missing or malformed: the shared "unknown" budget
    return st.context.ip_address


# Every OpenRouter request of this visitor counts against their daily limit (identified by IP, stored only hashed).
ip = visitor_ip()
usage = UsageGuard(usage_store(), ip, UsageLimits.from_env())
# Bot check (Cloudflare Turnstile) before the first AI step of a session; off without TURNSTILE_SECRET_KEY.
turnstile = TurnstileConfig.from_env()
human_check = TurnstileVerifier(turnstile, remote_ip=ip) if turnstile else None
controller = InterviewController(st.session_state, usage=usage, human_check=human_check)
ai_notice(controller)
VIEWS[controller.state.stage](controller)
footer(controller)
