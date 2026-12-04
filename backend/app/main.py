import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.v1.endpoints import health
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.logging import configure_logging
from app.core.middleware import CSRFMiddleware, RequestContextMiddleware

logger = logging.getLogger("pakfind.errors")

# Stable machine-readable error codes for clients (consistent error format, Batch 6).
ERROR_CODES = {
    400: "bad_request",
    401: "unauthenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_error",
    429: "rate_limited",
    500: "internal_error",
    501: "not_implemented",
    503: "unavailable",
}


def error_body(status_code: int, detail, request: Request, code: str | None = None) -> dict:
    return {
        "detail": detail,
        "error": code or ERROR_CODES.get(status_code, "error"),
        "request_id": getattr(request.state, "request_id", None),
    }


def create_application() -> FastAPI:
    """Application factory for creating a FastAPI instance."""
    configure_logging()
    docs = settings.api_docs_enabled
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.VERSION,
        # API docs are public in development only unless explicitly enabled (audit M-12).
        openapi_url=f"{settings.API_V1_STR}/openapi.json" if docs else None,
        docs_url=f"{settings.API_V1_STR}/docs" if docs else None,
        redoc_url=f"{settings.API_V1_STR}/redoc" if docs else None,
        # PakFind does not use FastAPI's built-in OpenTelemetry. Vercel installs its own
        # telemetry hooks, which FastAPI's request logging cannot call (TypeError on every
        # request), so it stays off.
        telemetry={"tracing": False, "metrics": False, "logs": False},
    )

    # Attach security middlewares (last added runs first).
    app.add_middleware(CSRFMiddleware)
    if settings.cors_origins:
        # Exact origins only; "*" is refused outside development (audit M-4).
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type", "Authorization", "X-CSRF-Token", "X-Request-ID"],
            expose_headers=["X-Request-ID", "Retry-After", "X-CSRF-Token"],
        )
    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(StarletteHTTPException)
    async def http_exception(request: Request, exc: StarletteHTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content=error_body(exc.status_code, exc.detail, request, getattr(exc, "error_code", None)),
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_exception(request: Request, exc: RequestValidationError):
        # Field errors without the submitted values, so passwords or tokens are never echoed back.
        errors = [
            {k: v for k, v in err.items() if k not in ("input", "ctx", "url")}
            for err in exc.errors()
        ]
        return JSONResponse(status_code=422, content=error_body(422, jsonable_encoder(errors), request))

    @app.exception_handler(Exception)
    async def unhandled_exception(request: Request, exc: Exception):
        # Never leak stack traces or SQL to clients; log them with the request id.
        request_id = getattr(request.state, "request_id", None)
        logger.exception("Unhandled error request_id=%s path=%s", request_id, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "Internal server error", "error": "internal_error", "request_id": request_id},
            headers={"X-Request-ID": request_id or ""},
        )

    # Mount API v1 router
    app.include_router(api_router, prefix=settings.API_V1_STR)

    # Mount health router at root level as well for /health access
    app.include_router(health.router)

    @app.get("/", summary="Root Endpoint")
    async def root():
        return {
            "project": settings.PROJECT_NAME,
            "version": settings.VERSION,
            "status": "running",
        }

    return app


app = create_application()
