"""Global CSS and the loading overlay for the Streamlit UI."""

import html as _html

GLOBAL_CSS = """
<style>
/* Bigger navigation buttons */
.st-key-next_btn button, .st-key-back_btn button {
    min-width: 140px; min-height: 48px; padding: 0.6rem 1.8rem; font-size: 1.1rem;
}
.st-key-next_btn button p, .st-key-back_btn button p { font-size: 1.1rem; font-weight: 600; }

/* Main call-to-action buttons ("Start interview", "Start interview again"): bigger than the nav buttons */
.st-key-start_btn button, .st-key-restart_btn button { min-width: 240px; min-height: 52px; padding: 0.7rem 2rem; }
.st-key-start_btn button p, .st-key-restart_btn button p { font-size: 1.15rem; font-weight: 600; }
/* "Save results as PDF" next to "Start interview again": same size, white */
.st-key-save_pdf_btn button { min-width: 240px; min-height: 52px; padding: 0.7rem 2rem; }
.st-key-save_pdf_btn button p { font-size: 1.15rem; font-weight: 600; }

/* Back stays white, with a neutral (not themed) hover */
.st-key-back_btn button {
    background: #ffffff; color: #111827; border: 1px solid #d1d5db;
}
.st-key-back_btn button:hover, .st-key-back_btn button:focus:not(:active) {
    background: #f3f4f6; color: #111827; border-color: #9ca3af;
}

/* Input fields: black border on hover/focus instead of the theme colour */
[data-baseweb="textarea"]:hover, [data-baseweb="textarea"]:focus-within,
[data-baseweb="input"]:hover, [data-baseweb="input"]:focus-within {
    border-color: #000000 !important;
}

/* Job link and CV rows: keep the field and its button side by side even on phones (Streamlit stacks columns < 640px) */
.st-key-job_url_row [data-testid="stHorizontalBlock"],
.st-key-cv_row [data-testid="stHorizontalBlock"] { flex-wrap: nowrap !important; gap: 0.5rem; }
.st-key-job_url_row [data-testid="stColumn"], .st-key-cv_row [data-testid="stColumn"] { min-width: 0 !important; }
.st-key-job_url_row [data-testid="stColumn"]:first-child,
.st-key-cv_row [data-testid="stColumn"]:first-child { flex: 1 1 auto !important; width: auto !important; }
.st-key-job_url_row [data-testid="stColumn"]:last-child,
.st-key-cv_row [data-testid="stColumn"]:last-child { flex: 0 0 auto !important; width: auto !important; }
.st-key-fetch_url_btn button { min-height: 2.5rem; white-space: nowrap; }

/* Remove-the-fetched-position and remove-the-CV buttons: red bin */
.st-key-clear_url_btn button, .st-key-clear_cv_btn button {
    min-height: 2.5rem; background: #dc2626; color: #ffffff; border: 1px solid #dc2626;
}
.st-key-clear_url_btn button:hover, .st-key-clear_url_btn button:focus:not(:active),
.st-key-clear_cv_btn button:hover, .st-key-clear_cv_btn button:focus:not(:active) {
    background: #b91c1c; color: #ffffff; border-color: #b91c1c;
}
.st-key-clear_url_btn button:active, .st-key-clear_cv_btn button:active { background: #991b1b; color: #ffffff; }

/* LLM model cards (start page): white cards of equal height; the chosen one gets a black border and a shadow */
.st-key-model_picker [data-testid="stHorizontalBlock"] { align-items: stretch; padding-bottom: 24px; }
.st-key-model_picker [data-testid="stColumn"] > div, .st-key-model_picker [data-testid="stElementContainer"],
.st-key-model_picker .stButton { height: 100%; }
.st-key-model_picker button {
    height: 100%; min-height: 104px; padding: 0.8rem 1rem; border-radius: 12px;
    align-items: flex-start; justify-content: flex-start; gap: 0.4rem; text-align: left;
    background: #ffffff !important; color: #374151 !important; border: 1px solid #d1d5db !important;
    transition: border-color .15s, box-shadow .15s, transform .15s;
}
.st-key-model_picker button p { font-size: 0.9rem; text-align: left; margin: 0; }
.st-key-model_picker button p strong { font-size: 1.05rem; color: #111827; }
.st-key-model_picker button:hover, .st-key-model_picker button:focus-visible {
    border-color: #000000 !important; color: #111827 !important;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.12); transform: translateY(-1px);
}
.st-key-model_picker [data-testid="stBaseButton-primary"],
.st-key-model_picker [data-testid="stBaseButton-primary"]:hover,
.st-key-model_picker [data-testid="stBaseButton-primary"]:focus:not(:active) {
    border: 2px solid #000000 !important; color: #111827 !important;
    box-shadow: 0 8px 22px rgba(0, 0, 0, 0.28);
}

/* Options of a multiple-choice question: easier to read (Streamlit draws them at 14-16px depending on the version) */
.st-key-answer_options [data-testid="stRadio"] [role="radiogroup"] label p,
.st-key-answer_options [data-testid="stCheckbox"] label p { font-size: 1.125rem; line-height: 1.5; }

/* "Restart the test interview" rendered as a plain link */
.st-key-restart_link button { padding: 0; min-height: 0; }
.st-key-restart_link button p { text-decoration: underline; color: #6b7280; }
.st-key-restart_link button:hover p { color: #111827; }
</style>
"""


def loading_overlay(title: str, message: str) -> str:
    """Full-screen progress overlay for `st.html` (CSS only — `st.html` strips SVG).

    Also hides any stale Streamlit dialog: a dialog stays in the DOM until the script run
    that dropped it finishes, which would otherwise cover the overlay during a slow call.
    """
    return f"""
<style>
[data-testid="stDialog"], div[role="dialog"] {{ display: none !important; }}
@keyframes lo-spin {{ to {{ transform: rotate(360deg); }} }}
@keyframes lo-bar {{ 0% {{ left: -40%; }} 100% {{ left: 100%; }} }}
@keyframes lo-fade {{ from {{ opacity: 0; }} }}
.lo-backdrop {{
    position: fixed; inset: 0; z-index: 1000000;
    display: flex; align-items: center; justify-content: center; padding: 16px;
    background: rgba(17, 24, 39, 0.45); backdrop-filter: blur(3px);
    animation: lo-fade .2s ease-out;
}}
.lo-card {{
    box-sizing: border-box; width: 100%; max-width: 380px; padding: 32px 28px 28px;
    background: #ffffff; color: #111827; border-radius: 18px; text-align: center;
    box-shadow: 0 20px 50px rgba(0, 0, 0, 0.25);
    font-family: "Source Sans Pro", system-ui, sans-serif;
}}
.lo-spinner {{
    width: 56px; height: 56px; margin: 0 auto 18px; border-radius: 50%;
    border: 6px solid #e5e7eb; border-top-color: #16a34a; animation: lo-spin .9s linear infinite;
}}
.lo-title {{ font-size: 1.25rem; font-weight: 700; margin-bottom: 6px; }}
.lo-msg {{ font-size: 1rem; color: #4b5563; margin-bottom: 20px; }}
.lo-track {{ position: relative; height: 6px; overflow: hidden; border-radius: 3px; background: #e5e7eb; }}
.lo-bar {{
    position: absolute; top: 0; left: -40%; width: 40%; height: 100%; border-radius: 3px;
    background: #16a34a; animation: lo-bar 1.2s ease-in-out infinite;
}}
@media (prefers-reduced-motion: reduce) {{ .lo-spinner, .lo-bar {{ animation-duration: 3s; }} }}
</style>
<div class="lo-backdrop" role="status" aria-live="polite">
  <div class="lo-card">
    <div class="lo-spinner" aria-hidden="true"></div>
    <div class="lo-title">{_html.escape(title)}</div>
    <div class="lo-msg">{_html.escape(message)}</div>
    <div class="lo-track" aria-hidden="true"><div class="lo-bar"></div></div>
  </div>
</div>
"""
