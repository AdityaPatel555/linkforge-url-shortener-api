"""FastAPI application entry point for LinkForge — URL Shortener API."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.core.config import get_settings
from app.core.exceptions import LinkForgeError
from app.database.connection import init_db
from app.routers import redirects, urls

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Initialize database tables on application startup."""
    init_db()
    yield


def create_application() -> FastAPI:
    """Application factory creating and configuring the FastAPI instance."""
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "A clean, educational REST API for shortening URLs, handling HTTP "
            "redirects, managing link expiration, and tracking click analytics.\n\n"
            "**Note:** This educational version does not implement authentication; "
            "URL management and analytics endpoints are publicly accessible."
        ),
        lifespan=lifespan,
    )

    @application.exception_handler(LinkForgeError)
    async def linkforge_error_handler(
        _request: Request,
        exc: LinkForgeError,
    ) -> JSONResponse:
        """Translate domain exceptions into consistent JSON error responses."""
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message},
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(
        _request: Request,
        exc: Exception,
    ) -> JSONResponse:
        """Prevent internal tracebacks or database details from leaking to clients."""
        logger.exception("Unhandled exception while processing request", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected internal server error occurred."},
        )

    @application.get("/health", tags=["System"], summary="API health check")
    def health_check() -> dict[str, str]:
        """Simple health check endpoint verifying the API process is running."""
        return {"status": "ok", "service": settings.app_name}

    # Register specific API routes before the catch-all /{short_code} redirect route.
    application.include_router(urls.router)
    application.include_router(redirects.router)

    return application


app = create_application()
