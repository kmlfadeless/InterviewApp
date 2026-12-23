# Views (Streamlit UI)

- Use Streamlit components first; custom styling via `st.html` + `.st-key-<widget key>` CSS classes.
- `st.html` sanitises with DOMPurify's HTML-only profile and **silently strips `<svg>`**. Anything with SVG
  (charts, gauges, icons) must go through `st.components.v1.html` (iframe), as `components/score_card.py` does.
- Dialog buttons that must change app state use `on_click` callbacks (a dialog click only reruns the dialog fragment).
- Slow work (LLM calls) runs in its own `loading` stage behind `loading_overlay()`: a dialog stays on screen until
  the run that dropped it finishes, so the overlay also hides stale dialogs via CSS.
- Verify visual changes in a real browser (Playwright + system Chrome against `streamlit run`), not by opening
  the generated HTML directly — a standalone preview skips Streamlit's sanitiser.
- Score meaning is always conveyed in text + aria attributes, never by colour alone.

## Bot check (start page, main only)

`human_check` (`components/turnstile.py`) renders below the usage panel while `controller.needs_human_check`: the
`human_check` container with the Turnstile widget (a `st.components.v2` component, `isolate_styles=False`, keyed by
`human_check_attempt` and language so a failed token or a language switch remounts it), a warning for
`human_check_error` and a caption naming Cloudflare with the privacy link. The token arrives as a trigger value →
`verify_human` → `st.rerun()`; a widget error → `human_check_failed`. After `MAX_HUMAN_CHECK_ATTEMPTS` no widget is
mounted, only the reload message. `start_btn` is disabled until the check passes. AppTest renders the component but
can't produce a token: controller tests cover verification.

## Job link flow (start page)

Entering a link (Enter/blur) calls `submit_job_url`; the Fetch button (`fetch_url_btn` → `fetch_job_url`, needed
on touch screens and for retrying an unchanged link) does the same → the view shows `loading_overlay` and calls
`detect_position`. On success the link and title fields are rendered **disabled** under different widget keys
(`job_url_locked`, `position_detected`) and a red bin button (`clear_url_btn` → `clear_job_url`) reverts to the
editable fields (`job_url_input`, `position_input`). The job description text area follows the same rule:
`description_detected` (disabled, the detected details rendered with `position.*` locale labels) vs `description_input`
(optional free text, capped at `Position.MAX_DESCRIPTION_LENGTH`, passed with the title to `start`/the CV-match methods). Both buttons share the `job_url_row` container, which CSS
keeps on one row on phones. Below them a caption names the recognised platforms (`start.job_url_platforms`); a
failed import shows `url_error` and leaves the typed title and description untouched.

## CV upload (start page)

Above it, the bordered `cv_consent_box` (notice + `cv_consent_checkbox`, rendered with an analysed CV too) enables the
uploader; unticking also pops `cv_upload` from the widget state. Below it, the tertiary `demo_cv_btn` → `use_demo_cv`.
`st.file_uploader` (`cv_upload`, PDF only, disabled without consent) calls `submit_cv` on change (`clear_cv` when the file is removed) → the view
shows `loading_overlay` and calls `analyze_cv`. On success the uploader is replaced by a `cv_row` (check + file name +
red bin `clear_cv_btn`) and an expander with the profile; not rendering the uploader drops its widget state, so it comes
back empty after the bin. LLM-produced profile text is Markdown-escaped (`_md`) or rendered with `st.text`.

Below the profile, `_cv_match` shows the CV-vs-position score card (`score_card(score, 100, aria_label=...)`) in the
`cv_match` container. The LLM call runs at the end of `render`, only when Start wasn't clicked (so committing a title by
clicking Start doesn't wait for it): `needs_cv_match(name)` → `loading_overlay` → `match_cv(name)` → rerun.

## LLM model cards (start page)

`_model_picker` renders the `model_picker` container (above the settings): one `st.button` per `LlmModel` in columns
(`model_<key>`, label = bold title + vendor + `model.<key>_hint`), `on_click` → `set_model`. The chosen one is
`type="primary"` with a check icon; `styles.py` draws all of them as white cards and the primary one with a black border
and a shadow (hover gives the others a black border and a light shadow).

## Interview settings (start page)

`_settings` renders the `settings` container (below the CV match, above Start): `st.slider`s (`cv_questions_slider`
— disabled without an analysed CV —, `hard_questions_slider`, `code_review_slider`, `soft_questions_slider`) and an
`st.select_slider` (`answer_length_slider`, options `AnswerLength`). `_SETTING_KEYS` maps `update_settings` arguments
to widget keys. They report through one `on_change` callback, so the question count in the intro is current in the same
run. `code_review_slider` goes up to the hard-skill count (disabled at 0; a slider needs max > min): the callback writes
the clamped value back into its widget state when hard skills go down. The select slider's labels are computed up
front because Streamlit may call `format_func` outside the script run. In AppTest the settings sliders stay in the
tree as stale elements after Start (see `_pin_stale_settings` in `tests/test_app.py`).

## Question page

Code (`question.snippet`) is shown with `st.code` (also on the results page, `show_code`). Free text: `st.text_area`
sized by the answer length. Choice: `st.radio` (key `answer_<i>`) or one `st.checkbox` per option (`answer_<i>_<j>`)
for `multiple`; option labels are LLM text, escaped with `escape_markdown(..., keep_code=True)` so inline code stays
code. Re-fetch AppTest widgets after each run (a handle from the previous tree doesn't send its value).

## Results page

Per-answer boxes, the overall score card, then `_summary` (bordered `summary` container: overview, strengths,
problems and other positions as `Advice` lists, the CV comparison only when the summary has one). LLM text goes through
`escape_markdown(..., keep_code=True)`. While `summary_pending`, the view ends with `loading_overlay` →
`controller.summarize()` → rerun; on `summary_error` a warning and `summary_retry_btn` (`retry_summary`).
At the bottom, the centered `results_actions` row: `save_pdf_btn` (`st.download_button`, `on_click="ignore"`, data =
`controller.result_pdf()`, hidden while `summary_pending` so the PDF includes the summary) and `restart_btn`.
AppTest: after Start, stale start-page **buttons** stay in the tree too, and their `on_click` fires on the next run
(their old state is gone, so `False` counts as a change). With an analysed CV, the stale `clear_cv_btn` clears the
profile on the first Next. A browser never sends widgets that aren't on screen, so this is test-only.
