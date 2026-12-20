"""The AI notice at the top and the legal footer of every screen (Impressum, privacy, terms of use, clear data)."""

import streamlit as st

from interview.controllers import InterviewController
from interview.models import Language

# The Impressum is the one of the operator's portfolio (no second copy of the postal address here).
IMPRESSUM_URLS = {
    Language.GERMAN: "https://lozhkin.dev/de/impressum/",
    Language.UKRAINIAN: "https://lozhkin.dev/uk/impressum/",
    Language.ENGLISH: "https://lozhkin.dev/legal-notice/",
    Language.RUSSIAN: "https://lozhkin.dev/legal-notice/",
}
# The author's portfolio, linked in the footer.
PORTFOLIO_URLS = {
    Language.GERMAN: "https://lozhkin.dev/de/",
    Language.UKRAINIAN: "https://lozhkin.dev/uk/",
    Language.ENGLISH: "https://lozhkin.dev/",
    Language.RUSSIAN: "https://lozhkin.dev/",
}
# The privacy notice and the terms of use are pages of this app (see `privacy_view`): German is binding, English a
# translation.
PRIVACY_PAGE = "privacy"
TERMS_PAGE = "terms"
LEGAL_PAGES = (PRIVACY_PAGE, TERMS_PAGE)

# The app is a demo and must not appear in search engines (no page of it). Streamlit has no setting for <head>, so the
# tag is added from the page; the self-hosted server also sends `X-Robots-Tag` and has it in the HTML it serves.
ROBOTS = "noindex, nofollow, noarchive, nosnippet, noimageindex"
_NOINDEX_JS = f"""<script>
(() => {{
  const head = document.head;
  let tag = head.querySelector('meta[name="robots"]');
  if (!tag) {{ tag = document.createElement("meta"); tag.name = "robots"; head.prepend(tag); }}
  tag.content = "{ROBOTS}";
}})();
</script>"""


def noindex() -> None:
    """Ask search engines not to index or follow any page of the app (every page calls this first)."""
    st.html(_NOINDEX_JS, unsafe_allow_javascript=True)


def legal_page_url(page: str, language: Language) -> str:
    """Relative link to a legal page in the language closest to `language` (opens in a new tab: Streamlit renders
    Markdown links with target=_blank, so a running interview is never left)."""
    return f"?page={page}&lang={'de' if Language(language) == Language.GERMAN else 'en'}"


def privacy_url(language: Language) -> str:
    """Relative link to the privacy notice (see `legal_page_url`)."""
    return legal_page_url(PRIVACY_PAGE, language)


def ai_notice(controller: InterviewController) -> None:
    """Compact, always visible: an educational AI demo, AI can be wrong, not a professional assessment."""
    with st.container(key="ai_notice"):
        st.caption(f":material/school: {controller.t('legal.notice', privacy=privacy_url(controller.state.language))}")


def footer(controller: InterviewController) -> None:
    """Links to the author's portfolio, the Impressum, the privacy notice and the terms of use, plus "clear my data"
    (every screen)."""
    t, language = controller.t, controller.state.language

    def clear() -> None:
        controller.clear_session()
        # Widget values (typed position, description, answers, consent) are session data too.
        for key in list(st.session_state.keys()):
            if key not in (controller.STATE_KEY, controller.SESSION_KEY, controller.STEPS_KEY):
                del st.session_state[key]
        st.session_state["session_cleared"] = True

    st.divider()
    with st.container(key="legal_footer", horizontal=True, horizontal_alignment="center", vertical_alignment="center"):
        st.markdown(
            f"[{t('legal.author')}]({PORTFOLIO_URLS[language]}) · [{t('legal.impressum')}]({IMPRESSUM_URLS[language]})"
            f" · [{t('legal.privacy')}]({privacy_url(language)})"
            f" · [{t('legal.terms')}]({legal_page_url(TERMS_PAGE, language)})",
            width="content",
        )
        st.button(
            t("legal.clear_session"),
            key="clear_session_btn",
            icon=":material/delete_sweep:",
            type="tertiary",
            help=t("legal.clear_session_help"),
            on_click=clear,
        )
    if st.session_state.pop("session_cleared", False):
        st.toast(t("legal.session_cleared"), icon=":material/check_circle:")
