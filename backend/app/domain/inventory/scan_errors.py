"""Scan errors that clients can show in the user's language.

A ``ScanError`` is an ``HTTPException`` whose English ``detail`` (kept for the
audit log and API clients) travels together with a stable ``code`` and its
``params``. The handler adds them to the error body as ``message_code`` and
``message_params``, the same fields a successful ``InventoryScanResponse``
carries, so the frontend translates both through one table.
"""

from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse


class ScanError(HTTPException):
    def __init__(self, status_code: int, detail: str, code: str, params: dict[str, Any] | None = None):
        super().__init__(status_code=status_code, detail=detail)
        self.code = code
        self.params = params or {}


def scan_error_code(exc: Exception) -> tuple[str | None, dict[str, Any]]:
    """The code and params of an exception, or (None, {}) for any other error."""
    if isinstance(exc, ScanError):
        return exc.code, exc.params
    return None, {}


async def scan_error_handler(_request: Request, exc: ScanError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "message_code": exc.code, "message_params": exc.params},
        headers=exc.headers,
    )
