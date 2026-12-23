"""Errors shared across layers. Each carries a translatable `Message` that is safe to show to the user."""

from typing import Any

from interview.i18n import Message


class PositionDetectionError(Exception):
    """Base class: the position could not be determined from a job link.

    `key` is a locale key (see `locales/*.json`); `params` fill its placeholders.
    """

    def __init__(self, key: str, **params: Any):
        super().__init__(key)
        self.message = Message(key, params)


class InvalidJobUrlError(PositionDetectionError):
    """The text is not a usable link to one job posting (detected before any network call)."""


class UnsupportedJobBoardError(InvalidJobUrlError):
    """The link is not on a recognised job platform (`interview.models.job_url.JOB_BOARDS`); nothing is fetched."""


class PageUnavailableError(PositionDetectionError):
    """The posting could not be imported automatically (not offered for the platform, refused, failed or blocked).
    Users always see the same advice to paste the description; the reason stays in `message.params["detail"]`."""


class PositionNotFoundError(PositionDetectionError):
    """The page does not contain a job opening."""


class AmbiguousPositionError(PositionDetectionError):
    """The page lists several openings, so we can't tell which one is meant."""


class CvAnalysisError(Exception):
    """An uploaded CV could not be read or analysed. Carries a translatable `message` like `PositionDetectionError`."""

    def __init__(self, key: str, **params: Any):
        super().__init__(key)
        self.message = Message(key, params)


class CvMatchError(Exception):
    """The CV could not be matched against the position. Carries a translatable `message`."""

    def __init__(self, key: str, **params: Any):
        super().__init__(key)
        self.message = Message(key, params)


class SummaryError(Exception):
    """The overall interview summary could not be written. Carries a translatable `message`."""

    def __init__(self, key: str, **params: Any):
        super().__init__(key)
        self.message = Message(key, params)


class UsageLimitError(Exception):
    """An OpenRouter request or AI operation was refused to protect the credits (see `services/usage_guard.py`).
    Carries a translatable `message`; `offer_access_code` says whether an access code could raise the limit."""

    offer_access_code = False

    def __init__(self, key: str, **params: Any):
        super().__init__(key)
        self.message = Message(key, params)


class BudgetExceededError(UsageLimitError):
    """The visitor's daily spending limit is reached."""

    def __init__(self, key: str, offer_access_code: bool = False, **params: Any):
        super().__init__(key, **params)
        self.offer_access_code = offer_access_code


class ServiceBudgetExceededError(UsageLimitError):
    """The app-wide daily spending cap is reached (for every visitor)."""


class BusyError(UsageLimitError):
    """Another AI operation is already running for the same visitor."""


class EvaluationRefusedError(UsageLimitError):
    """Some answers could not be evaluated because a spending limit refused their requests, even after waiting for the
    other evaluations' reservations to settle. `result` (an `InterviewResult`) holds every evaluation, the refused ones
    unevaluated, so the successful ones are kept; the message and the access-code offer are the limit's own."""

    def __init__(self, cause: UsageLimitError, result: Any):
        super().__init__(cause.message.key, **cause.message.params)
        self.offer_access_code = cause.offer_access_code
        self.cause = cause
        self.result = result


class HumanCheckRequiredError(UsageLimitError):
    """The session has not passed the bot check (Cloudflare Turnstile) yet: no AI step runs before it."""


class UsageUnavailableError(UsageLimitError):
    """The spending counters can't be read or written, so requests are refused (fail closed)."""
