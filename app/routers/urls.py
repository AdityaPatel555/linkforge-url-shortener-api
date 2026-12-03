"""API routes for creating, listing, inspecting, and deleting short URLs.

Notice that these routes do not contain raw SQL or business logic. Each route:
1. Receives validated input from FastAPI / Pydantic.
2. Receives a database Session via `Depends(get_db)`.
3. Delegates the work to `url_service`.
4. Returns a typed Pydantic response schema.
"""

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.database.connection import get_db
from app.schemas.url import (
    DeleteURLResponse,
    ErrorResponse,
    PaginatedURLResponse,
    URLCreate,
    URLResponse,
    URLStatsResponse,
)
from app.services import url_service

router = APIRouter(prefix="/api/v1/urls", tags=["URLs & Analytics"])


@router.post(
    "",
    response_model=URLResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a shortened URL",
    description=(
        "Validates an HTTP/HTTPS URL, optionally checks a custom alias and "
        "future expiration timestamp, stores the record in SQLite, and returns "
        "the generated short URL."
    ),
    responses={
        400: {"model": ErrorResponse, "description": "Reserved short code or invalid request"},
        409: {"model": ErrorResponse, "description": "Custom short code already exists"},
        422: {"description": "Validation error (invalid URL scheme, code format, or past expiry)"},
    },
)
def create_url_endpoint(
    payload: URLCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> URLResponse:
    """Create a new shortened URL."""
    return url_service.create_short_url(db=db, payload=payload, settings=settings)


@router.get(
    "",
    response_model=PaginatedURLResponse,
    status_code=status.HTTP_200_OK,
    summary="List stored short URLs",
    description=(
        "Returns a paginated list of stored short URLs ordered newest-first, "
        "along with total record counts and per-link click totals."
    ),
)
def list_urls_endpoint(
    page: int = Query(default=1, ge=1, description="Page number (starts at 1)."),
    page_size: int = Query(
        default=10,
        ge=1,
        le=100,
        description="Number of URL records per page (1 to 100).",
    ),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> PaginatedURLResponse:
    """Return a paginated list of shortened URLs."""
    return url_service.list_urls(
        db=db,
        page=page,
        page_size=page_size,
        settings=settings,
    )


@router.get(
    "/{short_code}/stats",
    response_model=URLStatsResponse,
    status_code=status.HTTP_200_OK,
    summary="Get analytics for a short URL",
    description=(
        "Returns metadata, total click count, last accessed timestamp, and "
        "recent click events for the specified short code."
    ),
    responses={
        404: {"model": ErrorResponse, "description": "Short URL not found"},
    },
)
def get_url_stats_endpoint(
    short_code: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> URLStatsResponse:
    """Return real-time database analytics for a short URL."""
    return url_service.get_url_stats(
        db=db,
        short_code=short_code,
        settings=settings,
    )


@router.delete(
    "/{short_code}",
    response_model=DeleteURLResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete a short URL",
    description=(
        "Deletes a shortened URL and automatically removes all associated "
        "click events via foreign-key cascade."
    ),
    responses={
        404: {"model": ErrorResponse, "description": "Short URL not found"},
    },
)
def delete_url_endpoint(
    short_code: str,
    db: Session = Depends(get_db),
) -> DeleteURLResponse:
    """Delete a shortened URL and its click history."""
    url_service.delete_url(db=db, short_code=short_code)
    return DeleteURLResponse(
        message="Short URL deleted successfully.",
        short_code=short_code,
    )
