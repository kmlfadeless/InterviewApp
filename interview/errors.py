"""Errors shared across layers. Each carries a message that is safe to show to the user."""

CHECK_LINK_HINT = "Please check that the link is correct."


class PositionDetectionError(Exception):
    """Base class: the position could not be determined from a job link."""

    def __init__(self, message: str):
        super().__init__(message)
        self.user_message = message


class InvalidJobUrlError(PositionDetectionError):
    """The text is not a usable http(s) URL (detected before any network call)."""


class PageUnavailableError(PositionDetectionError):
    """The page could not be downloaded or is not a readable web page."""


class PositionNotFoundError(PositionDetectionError):
    """The page does not contain a job opening."""


class AmbiguousPositionError(PositionDetectionError):
    """The page lists several openings, so we can't tell which one is meant."""
