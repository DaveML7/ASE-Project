"""The one exception a failed persistence operation raises, and the retry decorator built on it."""

from functools import wraps


class DbError(RuntimeError):
    """The db-manager rejected or failed a persistence operation."""

    def __init__(self, message: str, status_code: int | None = None, constraint: str | None = None):
        """Build the error.

        :param message: what failed
        :param status_code: HTTP status the db-manager answered with, if any
        :param constraint: name of the violated database constraint (409 only)
        """
        super().__init__(message)
        self.status_code = status_code
        self.constraint = constraint

    def conflicts_with(self, constraint: str) -> bool:
        """True if this is a 409 caused by the named constraint."""
        return self.status_code == 409 and self.constraint == constraint


def retry_on_conflict(constraint: str, attempts: int):
    """Decorator: call the function again (up to `attempts` calls in total) when the database
    reports a conflict on `constraint`; any other error, or the last conflict, propagates.

    Meant for optimistic work that re-reads its inputs on every call, so a retry sees the
    state the conflicting request left behind.
    """

    if attempts < 1:
        raise ValueError("attempts must be at least 1")

    def decorator(function):
        """Wrap one function with the retry."""

        @wraps(function)
        def wrapper(*args, **kwargs):
            """Run the function, again after a conflict on `constraint`, at most `attempts` times."""
            for attempt in range(1, attempts + 1):
                try:
                    return function(*args, **kwargs)
                except DbError as exc:
                    if not exc.conflicts_with(constraint) or attempt == attempts:
                        raise

        return wrapper

    return decorator
