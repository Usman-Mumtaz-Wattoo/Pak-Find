"""HTTP errors that carry a specific machine-readable code.

The uniform error body is ``{detail, error, request_id}``. ``error`` normally comes from
the status code (see ``app.main.ERROR_CODES``); ``CodedHTTPException`` overrides it so
clients can react to a specific case (for example ``email_not_verified`` on login)
without parsing the human-readable ``detail``.
"""

from typing import Any, Optional

from fastapi import HTTPException


class CodedHTTPException(HTTPException):
    def __init__(self, status_code: int, detail: Any, error_code: str, headers: Optional[dict] = None) -> None:
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.error_code = error_code
