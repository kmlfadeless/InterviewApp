"""Flag buttons for choosing the app language (start page only).

Flags are inline-SVG data URIs used as CSS backgrounds of ordinary `st.button`s. Not emoji: Windows
doesn't render flag emoji, and the Russian option deliberately uses the white-blue-white flag of the
Russian anti-war opposition, which has no emoji. Each button keeps the language's native name as its
(visually hidden) label, so screen readers announce "Deutsch", not a picture; the selected flag is
marked by a thick ring (shape, not colour) and "selected" in its accessible name.
"""

from collections.abc import Callable
from urllib.parse import quote

import streamlit as st

from interview.models import Language

_SVG = 'xmlns="http://www.w3.org/2000/svg"'
FLAG_SVGS: dict[Language, str] = {
    # Union Jack
    Language.ENGLISH: (
        f'<svg {_SVG} viewBox="0 0 60 30"><clipPath id="t"><path d="M30,15h30v15zv15h-30zh-30v-15zv-15h30z"/>'
        '</clipPath><path d="M0,0v30h60v-30z" fill="#012169"/>'
        '<path d="M0,0L60,30M60,0L0,30" stroke="#fff" stroke-width="6"/>'
        '<path d="M0,0L60,30M60,0L0,30" clip-path="url(#t)" stroke="#C8102E" stroke-width="4"/>'
        '<path d="M30,0v30M0,15h60" stroke="#fff" stroke-width="10"/>'
        '<path d="M30,0v30M0,15h60" stroke="#C8102E" stroke-width="6"/></svg>'
    ),
    Language.GERMAN: (
        f'<svg {_SVG} viewBox="0 0 5 3"><path fill="#000" d="M0 0h5v1H0z"/>'
        '<path fill="#DD0000" d="M0 1h5v1H0z"/><path fill="#FFCE00" d="M0 2h5v1H0z"/></svg>'
    ),
    Language.UKRAINIAN: (
        f'<svg {_SVG} viewBox="0 0 3 2"><path fill="#0057B7" d="M0 0h3v1H0z"/>'
        '<path fill="#FFD700" d="M0 1h3v1H0z"/></svg>'
    ),
    # White-blue-white flag of the Russian anti-war opposition (instead of the state flag)
    Language.RUSSIAN: (
        f'<svg {_SVG} viewBox="0 0 3 2"><path fill="#fff" d="M0 0h3v2H0z"/>'
        '<path fill="#1F5CCC" d="M0 0.6667h3v0.6667H0z"/></svg>'
    ),
}


def _css() -> str:
    flags = "\n".join(
        f'.st-key-lang_{lang.code} button {{ background-image: url("data:image/svg+xml,{quote(svg)}") !important; }}'
        for lang, svg in FLAG_SVGS.items()
    )
    return f"""
<style>
.st-key-lang_switcher button {{
    width: 42px; min-width: 42px; height: 28px; min-height: 28px; padding: 0;
    background-color: transparent !important; background-size: cover !important;
    background-position: center !important; background-repeat: no-repeat !important;
    border: 1px solid #9ca3af !important; border-radius: 4px; opacity: 0.85;
    transition: opacity .15s, transform .15s;
}}
.st-key-lang_switcher button:hover, .st-key-lang_switcher button:focus-visible {{ opacity: 1; transform: translateY(-1px); }}
/* Selected: full opacity + a thick dark ring (meaning not conveyed by colour alone) */
.st-key-lang_switcher [data-testid="stBaseButton-primary"] {{
    opacity: 1; outline: 3px solid #111827; outline-offset: 2px;
}}
/* Native language name stays in the accessible name but is not drawn over the flag */
.st-key-lang_switcher button p {{
    position: absolute; width: 1px; height: 1px; margin: -1px; padding: 0;
    overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; border: 0;
}}
{flags}
</style>
"""


def language_switcher(current: Language, on_change: Callable[[Language], None], selected_word: str) -> None:
    """Row of flag buttons, right-aligned. `selected_word` (translated) is appended to the
    accessible name of the current language's button."""
    st.html(_css())
    with st.container(key="lang_switcher", horizontal=True, horizontal_alignment="right", gap="small"):
        for lang in Language:
            is_current = lang == current
            label = f"{lang.native_name} ({selected_word})" if is_current else lang.native_name
            st.button(
                label,
                key=f"lang_{lang.code}",
                help=lang.native_name,
                type="primary" if is_current else "secondary",
                on_click=on_change,
                args=(lang,),
            )
