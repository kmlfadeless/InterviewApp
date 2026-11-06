"""The daily AI limit panel (start and results pages): why AI steps are paused, the access code form and the contact."""

import streamlit as st

from interview.controllers import InterviewController


def usage_panel(controller: InterviewController) -> None:
    state, t = controller.state, controller.t
    feedback = state.access_code_feedback
    if not (controller.limit_reached or feedback):
        return
    with st.container(key="usage_panel", border=True):
        if controller.limit_reached:
            st.subheader(t("usage.panel_title"), anchor=False)
            st.markdown(t(state.usage_notice))
            st.markdown(t("usage.panel_paused"))
        limits = controller.usage.limits if controller.usage else None
        if state.offer_access_code and limits:
            st.markdown(t("usage.panel_code", limit=f"{limits.elevated:.2f}"))

            def submit() -> None:
                controller.submit_access_code(st.session_state.get("access_code_input", ""))
                st.session_state["access_code_input"] = ""  # never keep the code around

            row = st.container(key="access_code_row")
            code_col, btn_col = row.columns([0.75, 0.25], vertical_alignment="bottom")
            code_col.text_input(t("usage.code_label"), key="access_code_input", type="password", on_change=submit)
            btn_col.button(t("usage.code_submit"), key="access_code_btn", use_container_width=True, on_click=submit)
        if feedback:
            if feedback.key == "usage.code_accepted":
                st.success(t(feedback), icon=":material/lock_open:")
            else:
                st.warning(t(feedback), icon=":material/lock:")
        if controller.limit_reached and limits:
            st.markdown(t("usage.panel_contact", email=limits.contact_email))
