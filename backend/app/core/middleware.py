"""Security and Request Processing Middlewares.

Provides:
- CSRFMiddleware: Enforces Double Submit Cookie verification on state-changing requests
  relying on cookie authentication.
- RequestContextMiddleware: request id, security headers and access logging (audit M-12).
"""

import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import settings
from app.core.security import verify_csrf_token

access_logger = logging.getLogger("pakfind.access")
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class CSRFMiddleware(BaseHTTPMiddleware):
    """CSRF protection middleware for cookie-authenticated state-changing requests.

    Validates that any state-changing request (POST, PUT, PATCH, DELETE) bearing an
    'access_token' cookie also supplies a matching 'X-CSRF-Token' header corresponding
    to the 'csrf_token' cookie.
    """

    SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        # Safe methods are exempt from CSRF validation
        if request.method in self.SAFE_METHODS:
            return await call_next(request)

        # Inspect if request relies on cookie authentication
        access_token = request.cookies.get("access_token")
        if access_token:
            csrf_cookie = request.cookies.get("csrf_token")
            csrf_header = request.headers.get("x-csrf-token")

            if (
                not csrf_cookie
                or not csrf_header
                or not verify_csrf_token(csrf_header, csrf_cookie)
            ):
                return JSONResponse(
                    status_code=403,
                    content={
                        "detail": "CSRF token missing or invalid",
                        "error": "forbidden",
                        "request_id": getattr(request.state, "request_id", None),
                    },
                )

        return await call_next(request)


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a request id, standard security headers and one access-log line per request.

    The log line contains method, path, status and duration only: no query
    string, headers, cookies or bodies, so tokens and personal data are not logged.
    """

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID_RE.match(incoming) else uuid.uuid4().hex
        request.state.request_id = request_id
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        response.headers["X-Request-ID"] = request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.url.path.startswith(f"{settings.API_V1_STR}/auth"):
            response.headers["Cache-Control"] = "no-store"
        if settings.COOKIE_SECURE:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        access_logger.info(
            "request_id=%s method=%s path=%s status=%s duration_ms=%.1f",
            request_id,
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response
