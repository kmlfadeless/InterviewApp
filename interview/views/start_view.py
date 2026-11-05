import streamlit as st

from interview.controllers import InterviewController
from interview.views.components import loading_overlay


@st.dialog("No position entered")
def _confirm_general_interview(controller: InterviewController) -> None:
    st.write(
        "You didn't enter a position, so the interview questions will be **general** "
        "rather than tailored to a specific role."
    )
    back_col, proceed_col = st.columns(2)
    if back_col.button("Go back", key="dialog_back", use_container_width=True):
        st.rerun()
    # A click inside a dialog only reruns the dialog, so the state change goes in on_click
    # and st.rerun() then closes the dialog with a full rerun.
    if proceed_col.button("Proceed", key="dialog_proceed", type="primary", use_container_width=True,
                          on_click=controller.confirm_general_interview):
        st.rerun()


def _job_url_field(controller: InterviewController) -> None:
    state = controller.state
    label = "Link to the job posting (optional)"
    # The keyed container lets styles.py keep the field and its button on one row on phones too.
    row = st.container(key="job_url_row")
    url_col, btn_col = row.columns([0.82, 0.18], vertical_alignment="bottom")
    if state.detected_title:
        # Locked while a detected title is in use; the red bin button reverts to manual entry.
        url_col.text_input(label, value=state.job_url, key="job_url_locked", disabled=True)
        btn_col.button("", icon=":material/delete:", key="clear_url_btn", use_container_width=True,
                       help="Remove the fetched position and enter the job title yourself",
                       on_click=controller.clear_job_url)
        st.caption(":green[:material/check_circle:] Position detected from the link.")
        return

    url_col.text_input(
        label, key="job_url_input", value=state.job_url,
        placeholder="https://company.com/careers/senior-python-developer",
        help="Paste the link and press Enter or tap Fetch — we'll read the job title from the page.",
        on_change=lambda: controller.submit_job_url(st.session_state.get("job_url_input", "")),
    )
    # Enter doesn't exist on touch keyboards in a useful way, so fetching also has an explicit button.
    btn_col.button("Fetch", icon=":material/search:", key="fetch_url_btn", use_container_width=True,
                   help="Read the job title from the linked page",
                   on_click=lambda: controller.fetch_job_url(st.session_state.get("job_url_input", "")))
    if state.url_error:
        st.error(state.url_error, icon=":material/link_off:")


def _position_field(controller: InterviewController) -> str:
    state = controller.state
    label = "Which position are you applying for?"
    if state.detected_title:
        st.text_input(label, value=state.detected_title, key="position_detected", disabled=True)
        return state.detected_title
    # `value` restores the name when we come back here (e.g. after a failed question generation).
    return st.text_input(label, key="position_input", value=state.position.name,
                         placeholder="e.g. Senior Python Developer")


def render(controller: InterviewController) -> None:
    state = controller.state
    st.title("💼 AI Interview")
    st.write(f"You will get {controller.question_count} interview questions, one at a time.")
    if state.error:
        st.error(f"Could not load questions: {state.error}")

    _job_url_field(controller)
    name = _position_field(controller)
    start_clicked = st.button("Start interview", key="start_btn", type="primary")

    if state.detection_pending:
        # Runs before handling Start, so a click that also blurred the link field waits for the result.
        st.html(loading_overlay("Reading the job posting", "Detecting the position from the link…"))
        controller.detect_position()
        st.rerun()

    if start_clicked:
        if controller.start(name):
            _confirm_general_interview(controller)
        else:
            st.rerun()
