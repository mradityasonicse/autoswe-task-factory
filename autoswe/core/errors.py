from typing import Any, Dict, Optional


class AutoSWEError(Exception):
    """Base domain exception mapped to structured HTTP error responses."""

    status_code: int = 500
    code: str = "INTERNAL_ERROR"

    def __init__(self, message: str, code: Optional[str] = None, details: Optional[Dict[str, Any]] = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or {}


class InvalidRequestError(AutoSWEError):
    status_code = 400
    code = "INVALID_REQUEST"


class UnauthorizedError(AutoSWEError):
    status_code = 401
    code = "NOT_AUTHENTICATED"


class ForbiddenError(AutoSWEError):
    status_code = 403
    code = "NOT_AUTHORIZED"


class NotFoundError(AutoSWEError):
    status_code = 404
    code = "RESOURCE_NOT_FOUND"


class ConflictError(AutoSWEError):
    status_code = 409
    code = "CONFLICTING_STATE"


class UnsupportedRuntimeError(AutoSWEError):
    status_code = 422
    code = "UNSUPPORTED_RUNTIME"
