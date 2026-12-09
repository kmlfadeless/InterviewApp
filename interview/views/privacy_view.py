"""The privacy notice (Datenschutzerklärung) of this deployment: `?page=privacy&lang=de|en`.

The text lives in `legal/privacy_<de|en>.md` (German is binding, English is a translation). It describes this
deployment's hosting and data flows, so each deployment (branch) has its own text.
"""

from pathlib import Path

import streamlit as st

LEGAL_DIR = Path(__file__).resolve().parents[2] / "legal"
LANGUAGES = {"de": "Deutsch", "en": "English"}


def render(lang: str) -> None:
    lang = lang if lang in LANGUAGES else "en"
    other = "en" if lang == "de" else "de"
    with st.container(horizontal=True, horizontal_alignment="right"):
        st.markdown(f"[{LANGUAGES[other]}](?page=privacy&lang={other})", width="content")
    # Plain Markdown written by the operator (no user or LLM text).
    st.markdown((LEGAL_DIR / f"privacy_{lang}.md").read_text(encoding="utf-8"))
