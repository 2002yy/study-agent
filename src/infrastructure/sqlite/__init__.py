"""SQLite infrastructure package."""


from typing import Callable, TypeVar

_T = TypeVar("_T")


def is_busy_error(error: Exception) -> bool:
    """Preserve the spend stores' existing SQLite contention classification."""
    message = str(error).lower()
    return "locked" in message or "busy" in message


def retry_busy(
    operation: Callable[[], _T], *, retries: int, busy_error: type[Exception],
    unavailable_error: type[Exception], label: str,
) -> _T:
    """Retry only the caller's explicit contention exception, never a send."""
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return operation()
        except busy_error as exc:
            last_error = exc
            if attempt >= retries:
                break
    raise unavailable_error(f"{label} stayed busy after {retries + 1} attempts: {last_error}")
