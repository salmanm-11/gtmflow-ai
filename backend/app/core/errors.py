"""Domain errors, rendered by one handler into a consistent JSON envelope."""

from typing import Any


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(self, message: str, *, details: Any = None, code: str | None = None):
        super().__init__(message)
        self.message = message
        self.details = details
        if code:
            self.code = code


class NotFound(AppError):
    status_code, code = 404, "not_found"


class Unauthorized(AppError):
    status_code, code = 401, "unauthorized"


class Forbidden(AppError):
    status_code, code = 403, "forbidden"


class Conflict(AppError):
    status_code, code = 409, "conflict"


class Invalid(AppError):
    status_code, code = 422, "validation_error"


class RateLimited(AppError):
    status_code, code = 429, "rate_limited"


class BudgetExceeded(AppError):
    status_code, code = 402, "ai_budget_exceeded"


class IntegrationError(AppError):
    """An external provider failed. `retryable` drives the retry policy."""

    status_code, code = 502, "integration_error"

    def __init__(self, message: str, *, retryable: bool = False,
                 retry_after: float | None = None, provider: str = "", **kw: Any):
        super().__init__(message, **kw)
        self.retryable = retryable
        self.retry_after = retry_after
        self.provider = provider


class IntegrationNotConfigured(IntegrationError):
    status_code, code = 424, "integration_not_configured"
