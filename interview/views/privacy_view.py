"""The legal pages of this deployment: privacy notice (`?page=privacy`) and terms of use (`?page=terms`), `&lang=de|en`.

The texts live in `legal/<page>_<de|en>.md` (German is binding, English is a translation). The privacy notice
describes this deployment's hosting and data flows, so each deployment (branch) has its own text.
"""

from pathlib import Path

import streamlit as st

LEGAL_DIR = Path(__file__).resolve().parents[2] / "legal"
LANGUAGES = {"de": "Deutsch", "en": "English"}
PAGES = ("privacy", "terms")


def render(lang: str, page: str = "privacy") -> None:
    page = page if page in PAGES else "privacy"
    lang = lang if lang in LANGUAGES else "en"
    other = "en" if lang == "de" else "de"
    with st.container(horizontal=True, horizontal_alignment="right"):
        st.markdown(f"[{LANGUAGES[other]}](?page={page}&lang={other})", width="content")
    # Plain Markdown written by the operator (no user or LLM text).
    st.markdown((LEGAL_DIR / f"{page}_{lang}.md").read_text(encoding="utf-8"))
