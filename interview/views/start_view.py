import streamlit as st

from interview.controllers import InterviewController
from interview.models import AnswerLength, CvMatch, InterviewSettings, LlmModel, Position
from interview.views.components import escape_markdown as _md
from interview.views.components import language_switcher, loading_overlay, score_card
from interview.views.components.legal import PORTFOLIO_URLS, privacy_url
from interview.views.components.turnstile import human_check
from interview.views.components.usage_panel import usage_panel


def _confirm_general_interview(controller: InterviewController) -> None:
    t = controller.t

    def body() -> None:
        st.write(t("dialog.no_position_text"))
        back_col, proceed_col = st.columns(2)
        if back_col.button(t("dialog.back"), key="dialog_back", use_container_width=True):
            st.rerun()
        # A click inside a dialog only reruns the dialog, so the state change goes in on_click
        # and st.rerun() then closes the dialog with a full rerun.
        if proceed_col.button(
            t("dialog.proceed"),
            key="dialog_proceed",
            type="primary",
            use_container_width=True,
            on_click=controller.confirm_general_interview,
        ):
            st.rerun()

    # Built per call (not a module-level decorator) so the title follows the app language.
    st.dialog(t("dialog.no_position_title"))(body)()


def _job_url_field(controller: InterviewController) -> None:
    state, t = controller.state, controller.t
    label = t("start.job_url_label")
    # The keyed container lets styles.py keep the field and its button on one row on phones too.
    row = st.container(key="job_url_row")
    url_col, btn_col = row.columns([0.82, 0.18], vertical_alignment="bottom")
    if state.detected_title:
        # Locked while a detected title is in use; the red bin button reverts to manual entry.
        url_col.text_input(label, value=state.job_url, key="job_url_locked", disabled=True)
        btn_col.button(
            "",
            icon=":material/delete:",
            key="clear_url_btn",
            use_container_width=True,
            help=t("start.clear_help"),
            on_click=controller.clear_job_url,
        )
        st.caption(f":green[:material/check_circle:] {t('start.detected')}")
        return

    url_col.text_input(
        label,
        key="job_url_input",
        value=state.job_url,
        placeholder="https://job-boards.greenhouse.io/company/jobs/1234567",
        help=t("start.job_url_help"),
        on_change=lambda: controller.submit_job_url(st.session_state.get("job_url_input", "")),
    )
    # Enter doesn't exist on touch keyboards in a useful way, so fetching also has an explicit button.
    btn_col.button(
        t("start.fetch"),
        icon=":material/search:",
        key="fetch_url_btn",
        use_container_width=True,
        help=t("start.fetch_help"),
        on_click=lambda: controller.fetch_job_url(st.session_state.get("job_url_input", "")),
    )
    st.caption(t("start.job_url_platforms"))
    if state.url_error:
        st.error(t(state.url_error), icon=":material/link_off:")


def _position_field(controller: InterviewController) -> str:
    state, t = controller.state, controller.t
    label = t("start.position_label")
    if state.detected_title:
        st.text_input(label, value=state.detected_title, key="position_detected", disabled=True)
        return state.detected_title
    # `value` restores the name when we come back here (e.g. after a failed question generation).
    return st.text_input(
        label, key="position_input", value=state.position.name, placeholder=t("start.position_placeholder")
    )


def _detected_description(controller: InterviewController) -> str:
    """The details read from the job posting, as plain text in the app language (they were translated at detection)."""
    position, t = controller.state.detected_position, controller.t
    lines = [
        f"{t(key)}: {value}"
        for key, value in (("position.company", position.company), ("position.seniority", position.seniority))
        if value
    ]
    if position.summary:
        lines += ["", position.summary]
    for key, items in (
        ("position.tech_stack", position.tech_stack),
        ("position.requirements", position.requirements),
        ("position.nice_to_have", position.nice_to_have),
        ("position.responsibilities", position.responsibilities),
    ):
        if items:
            lines += ["", f"{t(key)}:"] + [f"• {item}" for item in items]
    return "\n".join(lines).strip()


def _description_field(controller: InterviewController) -> str:
    """Job description: locked to the details read from the link, else optional free text typed by the candidate."""
    state, t = controller.state, controller.t
    label = t("start.description_label")
    if state.detected_title:
        # Shown only for reference: the detected details themselves go to the LLM (see Position.describe).
        st.text_area(
            label,
            value=_detected_description(controller) or t("start.description_none"),
            key="description_detected",
            disabled=True,
            height=200,
        )
        return ""
    # `value` restores the text when we come back here (e.g. after a failed question generation).
    return st.text_area(
        label,
        key="description_input",
        value=state.position.description or "",
        placeholder=t("start.description_placeholder"),
        help=t("start.description_help"),
        max_chars=Position.MAX_DESCRIPTION_LENGTH,
        height=200,
    )


def _cv_profile(controller: InterviewController) -> None:
    """What we read from the CV, so the candidate can check it was understood correctly."""
    profile, t = controller.state.candidate_profile, controller.t
    with st.expander(t("start.cv_profile")):
        if profile.summary:
            st.text(profile.summary)
        if profile.skills:
            st.markdown(f"**{t('start.cv_skills')}**")
            lines = (f"- **{_md(s.name)}**" + (f" — {_md(s.level)}" if s.level else "") for s in profile.skills)
            st.markdown("\n".join(lines))
        if profile.tech_stack:
            st.markdown(f"**{t('start.cv_tech')}**")
            st.markdown(" ".join(f"`{tech.replace('`', '')}`" for tech in profile.tech_stack))


def _cv_field(controller: InterviewController) -> None:
    state, t = controller.state, controller.t

    def on_consent() -> None:
        consent = st.session_state.get("cv_consent_checkbox", False)
        controller.set_cv_consent(consent)
        if not consent:
            st.session_state.pop("cv_upload", None)  # the uploader forgets the file as well

    # Before the uploader: what happens to the CV and the consent that enables it (unchecked by default). Shown with an
    # analysed CV too, so the consent can be withdrawn at any time.
    with st.container(key="cv_consent_box", border=True):
        st.markdown(t("start.cv_privacy_notice", privacy=privacy_url(state.language)))
        st.checkbox(t("start.cv_consent"), value=state.cv_consent, key="cv_consent_checkbox", on_change=on_consent)
    if state.candidate_profile:
        # Analysed: show the result instead of the uploader; the red bin removes the CV.
        row = st.container(key="cv_row")
        text_col, btn_col = row.columns([0.82, 0.18], vertical_alignment="center")
        text_col.markdown(f":green[:material/check_circle:] {t('start.cv_analyzed', name=_md(state.cv_name))}")
        btn_col.button(
            "",
            icon=":material/delete:",
            key="clear_cv_btn",
            use_container_width=True,
            help=t("start.cv_clear_help"),
            on_click=controller.clear_cv,
        )
        _cv_profile(controller)
        return

    def on_upload() -> None:
        file = st.session_state.get("cv_upload")
        if file and controller.state.cv_consent:
            controller.submit_cv(file.name, file.getvalue())
        else:  # the user removed the file from the uploader
            controller.clear_cv()

    # Not rendered while a profile is shown, so Streamlit drops the widget state and it comes back empty.
    st.file_uploader(
        t("start.cv_label"),
        type=["pdf"],
        key="cv_upload",
        help=t("start.cv_help"),
        on_change=on_upload,
        disabled=not state.cv_consent,
    )
    st.button(
        t("start.cv_demo"),
        key="demo_cv_btn",
        icon=":material/person_book:",
        type="tertiary",
        help=t("start.cv_demo_help"),
        on_click=controller.use_demo_cv,
    )
    if state.cv_error:
        st.error(t(state.cv_error), icon=":material/description:")


def _cv_match(controller: InterviewController, position_name: str, description: str) -> None:
    """How well the analysed CV matches the position: precise with a job link or a typed description, approximate
    with a typed title only, nothing to compare to without a title."""
    state, t = controller.state, controller.t
    if not state.candidate_profile:
        return
    if not controller.match_target(position_name, description):
        st.caption(f":material/info: {t('start.cv_match_no_position')}")
        return
    match = controller.current_cv_match(position_name, description)
    error = controller.current_cv_match_error(position_name, description)
    if not (match or error):
        return  # computed later in this run (see render)
    with st.container(key="cv_match"):
        st.subheader(t("start.cv_match_title"), anchor=False)
        if error:
            st.warning(t(error), icon=":material/warning:")
            return
        if match.approximate:
            st.info(t("start.cv_match_approximate"), icon=":material/info:")
        if match.summary:
            st.text(match.summary)  # LLM text from the uploaded CV: plain text
        score_card(match.score, CvMatch.MAX_SCORE, translate=t, aria_label=t("start.cv_match_title"))


def _model_picker(controller: InterviewController) -> None:
    """The LLM as three cards side by side (stacked on phones): one button each, the chosen one is a primary
    button that `styles.py` draws with a black border and a shadow, plus a check icon (not colour alone)."""
    state, t = controller.state, controller.t
    with st.container(key="model_picker"):
        st.subheader(t("start.model_title"), anchor=False)
        st.caption(t("start.model_intro"))
        for column, model in zip(st.columns(len(LlmModel)), LlmModel, strict=True):
            chosen = model == state.model
            # Not directly in the column: Streamlit >= 1.66 keeps a button placed there on one row and cuts the label
            # with an ellipsis (`st.button(wrap=None)`), which hides the second line. Nested, the label wraps (all versions).
            column.container(key=f"model_card_{model.key}").button(
                f"**{model.title}**\n\n{model.vendor} · {t(f'model.{model.key}_hint')}",
                key=f"model_{model.key}",
                icon=":material/check_circle:" if chosen else None,
                type="primary" if chosen else "secondary",
                use_container_width=True,
                on_click=controller.set_model,
                args=(model,),
            )


# Widget key per `update_settings` argument.
_SETTING_KEYS = {
    "cv_questions": "cv_questions_slider",
    "hard_questions": "hard_questions_slider",
    "code_review_questions": "code_review_slider",
    "soft_questions": "soft_questions_slider",
    "answer_length": "answer_length_slider",
}


def _settings(controller: InterviewController) -> None:
    """How many questions of each category and how much effort the answers take. The sliders report through
    `on_change` (which runs before the script), so the question count shown above them is already up to date."""
    state, t = controller.state, controller.t
    settings, has_cv = state.settings, state.candidate_profile is not None

    def on_change() -> None:
        # A key may be missing when the callback runs after the start page is gone: keep the current value then.
        current = controller.state.settings
        controller.update_settings(
            **{name: st.session_state.get(key, getattr(current, name)) for name, key in _SETTING_KEYS.items()}
        )
        # Fewer hard-skill questions may have lowered the code-review count: move that slider along.
        if _SETTING_KEYS["code_review_questions"] in st.session_state:
            st.session_state[_SETTING_KEYS["code_review_questions"]] = controller.state.settings.code_review_questions

    with st.container(key="settings"):
        st.subheader(t("start.settings_title"), anchor=False)
        st.caption(t("start.settings_intro"))
        limit = InterviewSettings.MAX_PER_CATEGORY
        st.slider(
            t("start.cv_questions"),
            0,
            limit,
            settings.cv_questions,
            key=_SETTING_KEYS["cv_questions"],
            on_change=on_change,
            disabled=not has_cv,
            help=t("start.cv_questions_help" if has_cv else "start.cv_questions_no_cv"),
        )
        st.slider(
            t("start.hard_questions"),
            0,
            limit,
            settings.hard_questions,
            key=_SETTING_KEYS["hard_questions"],
            on_change=on_change,
            help=t("start.hard_questions_help"),
        )
        # The callback writes this widget's state to clamp it when hard skills
        # decrease. Initialize through state too, without a competing default.
        code_review_key = _SETTING_KEYS["code_review_questions"]
        if code_review_key not in st.session_state:
            st.session_state[code_review_key] = settings.code_review_questions
        # Part of the hard-skill questions, so it goes up to their count (a slider needs max > min: 1 while disabled).
        st.slider(
            t("start.code_review_questions"),
            0,
            max(settings.hard_questions, 1),
            key=code_review_key,
            on_change=on_change,
            disabled=not settings.hard_questions,
            help=t("start.code_review_questions_help"),
        )
        st.slider(
            t("start.soft_questions"),
            0,
            limit,
            settings.soft_questions,
            key=_SETTING_KEYS["soft_questions"],
            on_change=on_change,
            help=t("start.soft_questions_help"),
        )
        # Labels computed up front: Streamlit may call format_func outside this script run.
        labels = {length: t(f"length.{length.value}") for length in AnswerLength}
        st.select_slider(
            t("start.answer_length"),
            options=list(AnswerLength),
            value=settings.answer_length,
            format_func=labels.__getitem__,
            key=_SETTING_KEYS["answer_length"],
            on_change=on_change,
            help=t("start.answer_length_help"),
        )
        st.caption(t(f"length.{settings.answer_length.value}_hint"))
        if not controller.question_count:
            st.warning(t("start.no_questions"), icon=":material/warning:")


def render(controller: InterviewController) -> None:
    state, t = controller.state, controller.t
    # Start page only: questions are generated in the chosen language, so it is fixed afterwards.
    language_switcher(state.language, controller.set_language, t("lang.selected"))
    with st.container(horizontal_alignment="center"):
        st.title(f"💼 {t('app.title')}", anchor=False, width="content")
        # The author's byline, on the start page only (the footer links the portfolio on every screen).
        st.caption(t("start.author", url=PORTFOLIO_URLS[state.language]), width="content")
    if state.error:
        st.error(t(state.error))
    usage_panel(controller)
    human_check(controller)  # the bot check, until this session has passed it

    _model_picker(controller)
    _job_url_field(controller)
    name = _position_field(controller)
    description = _description_field(controller)
    _cv_field(controller)
    _cv_match(controller, name, description)
    _settings(controller)
    with st.container(horizontal_alignment="center"):
        start_clicked = st.button(
            t("start.start"),
            key="start_btn",
            type="primary",
            disabled=not controller.question_count or controller.needs_human_check,
        )

    if state.detection_pending:
        # Runs before handling Start, so a click that also blurred the link field waits for the result.
        st.html(loading_overlay(t("start.detecting_title"), t("start.detecting_message")))
        controller.detect_position()
        st.rerun()

    if state.cv_pending:
        st.html(loading_overlay(t("start.cv_analyzing_title"), t("start.cv_analyzing_message")))
        controller.analyze_cv()
        st.rerun()

    if start_clicked:
        if controller.start(name, description):
            _confirm_general_interview(controller)
        else:
            st.rerun()
    elif controller.needs_cv_match(name, description):
        # After Start, so a click that also committed a new title starts the interview without waiting.
        st.html(loading_overlay(t("start.cv_matching_title"), t("start.cv_matching_message")))
        controller.match_cv(name, description)
        st.rerun()
