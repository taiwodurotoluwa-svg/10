"""Uniform API response envelopes and structured domain errors.

Compatible with both FastAPI's exception handler AND Goodness's `payments/router.py`
(`HTTPException` with `detail={"code": ..., "message": ...}`).
"""

from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from fastapi.responses import JSONResponse


class AppError(HTTPException):
    """Structured domain error rendering `{ "ok": false, "error": { "code", "message" } }`."""

    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        self.code = code
        self.message = message
        super().__init__(
            status_code=status_code,
            detail={"code": code, "message": message},
        )


def ok_response(data: Any, *, status_code: int = 200) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"ok": True, "data": data})


def error_response(code: str, message: str, *, status_code: int = 400) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"ok": False, "error": {"code": code, "message": message}},
    )
