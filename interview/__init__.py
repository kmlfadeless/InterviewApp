"""AI Interview application, structured as MVC.

- `models`      — domain data and rules (no Streamlit, no HTTP).
- `services`    — model-layer integrations: OpenRouter, question generation, answer evaluation.
- `controllers` — application flow: stages and user actions; owns the session state.
- `views`       — Streamlit rendering only; delegates every action to the controller.
"""
