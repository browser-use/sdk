from __future__ import annotations

from typing import Any

from .recovery import recovery


class BrowserUseError(Exception):
    """Raised when the Browser Use API returns a non-2xx response."""

    def __init__(
        self,
        status_code: int,
        message: str,
        detail: Any = None,
        retry_after: int | None = None,
    ) -> None:
        self.status_code = status_code
        self.message = message
        self.detail = detail
        self.retry_after = retry_after
        super().__init__(f"{status_code}: {message}")

    @property
    def recovery(self) -> dict[str, str]:
        """Safe diagnostic guidance without any server-provided content."""
        return recovery(self.status_code, getattr(self, "code", None))

    def __reduce__(self) -> tuple[Any, ...]:
        # Default exception pickling replays __init__(*args), which lacks the fields.
        return (_rebuild, (type(self), self.args), self.__dict__)


class APIKeySpendLimitError(BrowserUseError):
    """Raised on 402 when the monthly spend limit of the API key or the OAuth client is reached."""

    def __init__(
        self,
        status_code: int,
        message: str,
        detail: Any = None,
        retry_after: int | None = None,
        *,
        code: str,
        cap: float | None,
        spent: float | None,
    ) -> None:
        super().__init__(status_code, message, detail, retry_after)
        self.code = code
        self.cap = cap
        self.spent = spent


class CredentialNotSupportedError(BrowserUseError):
    """Raised when an API surface refuses a restricted credential (code ``credential_not_supported``)."""

    code = "credential_not_supported"

    def __init__(
        self,
        status_code: int,
        message: str,
        detail: Any = None,
        retry_after: int | None = None,
    ) -> None:
        super().__init__(
            status_code,
            "This API surface does not accept a restricted API key or an OAuth client. "
            f"Call API v4, or use an unrestricted API key. ({message})",
            detail,
            retry_after,
        )


def _rebuild(cls: type[BrowserUseError], args: tuple[Any, ...]) -> BrowserUseError:
    error = cls.__new__(cls)
    error.args = args
    return error
