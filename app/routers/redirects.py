"""Router handling public short-code redirects."""

from fastapi import APIRouter, Depends, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.url import ErrorResponse
from app.services import url_service

router = APIRouter(tags=["Redirects"])


@router.get(
    "/{short_code}",
    status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    summary="Redirect to the original URL",
    description=(
        "Looks up the short code, verifies that the link exists and has not "
        "expired, records a click event, and responds with an HTTP 307 "
        "Temporary Redirect to the destination URL."
    ),
    responses={
        307: {"description": "Temporary redirect to the original URL"},
        404: {"model": ErrorResponse, "description": "Short URL not found"},
        410: {"model": ErrorResponse, "description": "Short URL has expired"},
    },
)
def redirect_to_original_url(
    short_code: str,
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Resolve a short code, record a click, and redirect the visitor."""
    target_url = url_service.resolve_and_track_redirect(db=db, short_code=short_code)
    return RedirectResponse(
        url=target_url,
        status_code=status.HTTP_307_TEMPORARY_REDIRECT,
    )
