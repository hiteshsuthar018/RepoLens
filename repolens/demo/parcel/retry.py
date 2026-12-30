"""Retry logic in the fictional pricing network client."""

MAX_RETRIES = 3
INITIAL_DELAY_SECONDS = 0.25


def retry_delays() -> list[float]:
    """Return exponential backoff delays for transient pricing failures."""
    return [INITIAL_DELAY_SECONDS * 2 ** attempt for attempt in range(MAX_RETRIES)]


def is_retryable(status: int) -> bool:
    """Only retry transient response statuses; never retry permanent validation failures."""
    return status in {429, 500, 502, 503, 504}
