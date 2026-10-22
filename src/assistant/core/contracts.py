"""Types shared by every domain module."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class OwnerContext:
    """Who is acting. Always derived from authentication, never from a request body."""

    owner_id: str
    auth_session_id: str


class DomainError(Exception):
    """An expected failure with a stable code; routes turn it into the JSON error shape."""

    def __init__(
        self, code: str, message: str, retryable: bool = False, details: dict | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details or {}

    def to_json(self) -> dict:
        return {
            "code": self.code,
            "message": self.message,
            "retryable": self.retryable,
            "details": self.details,
        }


@dataclass(frozen=True)
class PageResult[T]:
    items: list[T] = field(default_factory=list)
    next_cursor: str | None = None
