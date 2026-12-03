"""The one exception a failed persistence operation raises."""


class DbError(RuntimeError):
    """The db-manager rejected or failed a persistence operation."""

    def __init__(self, message: str, status_code: int | None = None, constraint: str | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.constraint = constraint

    def conflicts_with(self, constraint: str) -> bool:
        return self.status_code == 409 and self.constraint == constraint
