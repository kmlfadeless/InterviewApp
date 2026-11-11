"""AI Interview — Streamlit entry point (`uv run streamlit run app.py`).

Wires the MVC pieces together: builds the controller on top of `st.session_state`
and renders the view for the current stage.
"""

import streamlit as st

from interview.controllers import InterviewController, Stage
from interview.services.usage_guard import UsageGuard, UsageLimits
from interview.services.usage_store import default_usage_store
from interview.views import evaluating_view, loading_view, question_view, results_view, start_view
from interview.views.components import GLOBAL_CSS, loading_overlay

VIEWS = {
    Stage.START: start_view.render,
    Stage.LOADING: loading_view.render,
    Stage.QUESTION: question_view.render,
    Stage.EVALUATING: evaluating_view.render,
    Stage.RESULTS: results_view.render,
}

st.set_page_config(page_title="AI Interview", page_icon="💼", layout="centered")
st.html(GLOBAL_CSS)


@st.cache_resource
def usage_store():
    """One store per server process, shared by all sessions (Upstash when configured, see usage_store.py)."""
    return default_usage_store()


# Every OpenRouter request of this visitor counts against their daily limit (identified by IP, stored only hashed).
usage = UsageGuard(usage_store(), st.context.ip_address, UsageLimits.from_env())
controller = InterviewController(st.session_state, usage=usage)
if controller.ai_step_running:
    # Streamlit started this run while an earlier one is still in an LLM call (fast reruns): wait for its result
    # instead of starting the same step twice, then render the state it left.
    st.html(loading_overlay(controller.t("waiting.title"), controller.t("waiting.message")))
    controller.wait_for_ai_step()
    st.rerun()
VIEWS[controller.state.stage](controller)
