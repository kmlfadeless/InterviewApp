"""The bot check on the start page: the Cloudflare Turnstile widget as a Streamlit v2 component.

The browser loads Cloudflare's script (`api.js`, explicit rendering) and renders the widget; its single-use token comes
back to Python as a trigger value and is redeemed on the server (`InterviewController.verify_human`). The component
is keyed by the attempt and the language, so a failed token or a language switch mounts a fresh widget.
Shown only while `controller.needs_human_check`.
"""

import streamlit as st

from interview.controllers import InterviewController
from interview.views.components.legal import privacy_url

# Trusted, constant code (no user or model text goes into it); the site key, action and language arrive as `data`.
_JS = """
const API = "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";

function loadTurnstile() {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  if (!window.__interviewTurnstile) {
    window.__interviewTurnstile = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = API;
      script.async = true;
      script.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error("turnstile")));
      script.onerror = () => {
        window.__interviewTurnstile = null; // a later mount may try again
        script.remove();
        reject(new Error("load"));
      };
      document.head.appendChild(script);
    });
  }
  return window.__interviewTurnstile;
}

export default function ({ data, parentElement, setTriggerValue }) {
  let box = parentElement.querySelector(".interview-turnstile");
  if (!box) {
    box = document.createElement("div");
    box.className = "interview-turnstile";
    parentElement.appendChild(box);
  }
  let widgetId = null;
  let gone = false;
  loadTurnstile()
    .then((turnstile) => {
      if (gone) return;
      box.replaceChildren();
      widgetId = turnstile.render(box, {
        sitekey: data.sitekey,
        action: data.action,
        language: data.language,
        theme: "light",
        size: "flexible",
        callback: (token) => setTriggerValue("token", token),
        "error-callback": (code) => {
          setTriggerValue("error", String(code));
          return true;
        },
      });
    })
    .catch(() => {
      if (!gone) setTriggerValue("error", "load");
    });
  return () => {
    gone = true;
    if (widgetId !== null && window.turnstile) {
      try {
        window.turnstile.remove(widgetId);
      } catch (e) {
        // already gone
      }
    }
  };
}
"""

_turnstile = st.components.v2.component("interview.turnstile", js=_JS, isolate_styles=False)


def human_check(controller: InterviewController) -> None:
    """The widget, its result and a short notice; nothing once the session has passed (or without the check)."""
    verifier = controller.human_check
    if verifier is None or not controller.needs_human_check:
        return
    state, t = controller.state, controller.t
    with st.container(key="human_check"):
        if controller.human_check_exhausted:
            st.warning(t(state.human_check_error or "human_check.reload"), icon=":material/shield:")
            st.caption(t("human_check.notice", privacy=privacy_url(state.language)))
            return
        result = _turnstile(
            key=f"turnstile_{state.human_check_attempt}_{state.language.code}",
            data={"sitekey": verifier.site_key, "action": verifier.action, "language": state.language.code},
            on_token_change=lambda: None,
            on_error_change=lambda: None,
        )
        token, error = getattr(result, "token", None), getattr(result, "error", None)
        if token:
            controller.verify_human(token)  # one quick request to Cloudflare, not an AI step
            st.rerun()  # without the widget; steps the missing check refused run again
        if error:
            controller.human_check_failed()
        if state.human_check_error:
            st.warning(t(state.human_check_error), icon=":material/shield:")
        st.caption(t("human_check.notice", privacy=privacy_url(state.language)))
