from typing import Any, Optional

from flask import Response, jsonify


def api_success(
    data: Any = None,
    message: str = "Success",
    status_code: int = 200,
    meta: Optional[dict[str, Any]] = None,
) -> tuple[Response, int]:
    """Return a consistent JSON success envelope."""
    payload: dict[str, Any] = {
        "status": "success",
        "message": message,
        "data": data,
    }
    if meta is not None:
        payload["meta"] = meta
    return jsonify(payload), status_code


def api_error(
    message: str,
    status_code: int = 400,
    error_code: str = "BAD_REQUEST",
    details: Any = None,
) -> tuple[Response, int]:
    """Return a consistent JSON error envelope."""
    payload: dict[str, Any] = {
        "status": "error",
        "error": {
            "code": error_code,
            "message": message,
        },
    }
    if details is not None:
        payload["error"]["details"] = details
    return jsonify(payload), status_code
