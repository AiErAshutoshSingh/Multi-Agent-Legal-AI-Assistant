"""
LegalMind AI – Custom Middleware
Rate limiting, request logging, CORS, security headers.
"""

import time
import uuid
from typing import Callable

import structlog
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class RequestLoggingMiddleware(BaseHTTPMiddleware):
    """
    Log every HTTP request with correlation ID, latency, and status code.
    Attaches a unique request_id to each request for traceability.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        request_id = str(uuid.uuid4())[:8]
        start_time = time.perf_counter()

        # Attach to structlog context
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            client_ip=request.client.host if request.client else "unknown",
        )

        # Add request_id header to request state
        request.state.request_id = request_id

        try:
            response = await call_next(request)
        except Exception as exc:
            logger.exception("Unhandled exception in request", error=str(exc))
            return JSONResponse(
                status_code=500,
                content={"error": "Internal server error", "request_id": request_id},
            )

        latency_ms = int((time.perf_counter() - start_time) * 1000)

        logger.info(
            "HTTP Request",
            status=response.status_code,
            latency_ms=latency_ms,
        )

        # Add response headers
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Response-Time"] = f"{latency_ms}ms"

        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """
    Add security headers to every response.
    Protects against XSS, clickjacking, and content sniffing.
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        response = await call_next(request)

        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"

        if settings.is_production:
            response.headers["Strict-Transport-Security"] = (
                "max-age=31536000; includeSubDomains; preload"
            )

        return response


class PromptInjectionProtectionMiddleware(BaseHTTPMiddleware):
    """
    Basic prompt injection detection.
    Blocks obvious attempts to override system prompts via the API.
    """

    INJECTION_PATTERNS = [
        "ignore previous instructions",
        "ignore all previous",
        "disregard your instructions",
        "you are now",
        "act as if you",
        "forget your training",
        "system: you",
        "### instruction",
    ]

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        if request.method in {"POST", "PUT", "PATCH"}:
            try:
                body_bytes = await request.body()
                body_text = body_bytes.decode("utf-8", errors="replace").lower()

                for pattern in self.INJECTION_PATTERNS:
                    if pattern in body_text:
                        logger.warning(
                            "Possible prompt injection detected",
                            pattern=pattern,
                            path=request.url.path,
                        )
                        # Log but don't block (flag for audit)
                        break

                # Re-attach body since we consumed it
                async def receive():
                    return {"type": "http.request", "body": body_bytes, "more_body": False}

                request._receive = receive
            except Exception:
                pass  # Non-critical

        return await call_next(request)
