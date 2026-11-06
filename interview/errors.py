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
    """The text is not a usable http(s) URL (detected before any network call)."""


class PageUnavailableError(PositionDetectionError):
    """The page could not be downloaded or is not a readable web page."""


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
