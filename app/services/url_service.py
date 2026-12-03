"""Service layer implementing URL shortening, redirects, analytics, and CRUD.

Keeping database queries and business rules in a dedicated service module keeps
FastAPI routers thin and easy to read, and allows business logic to be tested
directly if needed.
"""

import math
import secrets
import string

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import (
    DuplicateShortCodeError,
    ExpiredURLError,
    ReservedShortCodeError,
    ShortCodeGenerationError,
    URLNotFoundError,
    UnsafeURLError,
)
from app.database.models import ClickEvent, URL, utc_now
from app.schemas.url import (
    ClickEventResponse,
    PaginatedURLResponse,
    URLCreate,
    URLListItem,
    URLResponse,
    URLStatsResponse,
    validate_http_url,
)

BASE62_ALPHABET = string.ascii_letters + string.digits
MAX_CODE_GENERATION_ATTEMPTS = 10


def build_short_url(short_code: str, settings: Settings) -> str:
    """Build the full public short URL from the configured base URL."""
    return f"{settings.base_url.rstrip('/')}/{short_code}"


def generate_random_code(length: int) -> str:
    """Generate a cryptographically secure random Base62 short code."""
    return "".join(secrets.choice(BASE62_ALPHABET) for _ in range(length))


def _is_reserved_code(code: str, settings: Settings) -> bool:
    """Return True if a short code collides with a reserved route name."""
    return code.lower() in settings.reserved_codes


def _get_url_by_code(db: Session, short_code: str) -> URL | None:
    """Fetch a URL row by its exact short_code."""
    stmt = select(URL).where(URL.short_code == short_code)
    return db.scalar(stmt)


def _to_url_response(url_obj: URL, settings: Settings) -> URLResponse:
    """Convert a URL ORM model into a URLResponse schema."""
    return URLResponse(
        id=url_obj.id,
        original_url=url_obj.original_url,
        short_code=url_obj.short_code,
        short_url=build_short_url(url_obj.short_code, settings),
        created_at=url_obj.created_at,
        expires_at=url_obj.expires_at,
        is_active=url_obj.is_active,
    )


def create_short_url(
    db: Session,
    payload: URLCreate,
    settings: Settings,
) -> URLResponse:
    """Create and persist a new shortened URL with custom or random short code."""
    if payload.custom_code is not None:
        return _create_custom_short_url(db, payload, settings)
    return _create_random_short_url(db, payload, settings)


def _create_custom_short_url(
    db: Session,
    payload: URLCreate,
    settings: Settings,
) -> URLResponse:
    """Validate uniqueness and reserved routes before creating a custom alias."""
    custom_code = payload.custom_code
    assert custom_code is not None

    if _is_reserved_code(custom_code, settings):
        raise ReservedShortCodeError(custom_code)

    if _get_url_by_code(db, custom_code) is not None:
        raise DuplicateShortCodeError(custom_code)

    url_obj = URL(
        original_url=payload.original_url,
        short_code=custom_code,
        expires_at=payload.expires_at,
        is_active=True,
    )
    db.add(url_obj)
    try:
        db.commit()
    except IntegrityError as exc:
        # Protects against a race condition if two requests submit the same alias simultaneously.
        db.rollback()
        raise DuplicateShortCodeError(custom_code) from exc

    db.refresh(url_obj)
    return _to_url_response(url_obj, settings)


def _create_random_short_url(
    db: Session,
    payload: URLCreate,
    settings: Settings,
) -> URLResponse:
    """Generate a unique random short code and retry safely if a collision occurs."""
    for _ in range(MAX_CODE_GENERATION_ATTEMPTS):
        candidate = generate_random_code(settings.short_code_length)
        if _is_reserved_code(candidate, settings):
            continue
        if _get_url_by_code(db, candidate) is not None:
            continue

        url_obj = URL(
            original_url=payload.original_url,
            short_code=candidate,
            expires_at=payload.expires_at,
            is_active=True,
        )
        db.add(url_obj)
        try:
            db.commit()
        except IntegrityError:
            # Another concurrent request took this code between check and commit; retry.
            db.rollback()
            continue

        db.refresh(url_obj)
        return _to_url_response(url_obj, settings)

    raise ShortCodeGenerationError()


def resolve_and_track_redirect(db: Session, short_code: str) -> str:
    """Look up a short code, validate status/expiration, record a click, and return target URL."""
    url_obj = _get_url_by_code(db, short_code)
    if url_obj is None or not url_obj.is_active:
        raise URLNotFoundError(short_code)

    if url_obj.is_expired():
        raise ExpiredURLError(short_code)

    # Defense in depth: ensure no unsafe scheme is ever used in a redirect response.
    try:
        safe_target = validate_http_url(url_obj.original_url)
    except ValueError as exc:
        raise UnsafeURLError() from exc

    click_event = ClickEvent(url_id=url_obj.id, clicked_at=utc_now())
    db.add(click_event)
    db.commit()

    return safe_target


def list_urls(
    db: Session,
    page: int,
    page_size: int,
    settings: Settings,
) -> PaginatedURLResponse:
    """Return a paginated list of stored URLs ordered from newest to oldest."""
    total = db.scalar(select(func.count(URL.id))) or 0
    total_pages = math.ceil(total / page_size) if total > 0 else 0
    offset = (page - 1) * page_size

    stmt = (
        select(URL, func.count(ClickEvent.id).label("total_clicks"))
        .outerjoin(ClickEvent, URL.id == ClickEvent.url_id)
        .group_by(URL.id)
        .order_by(URL.created_at.desc(), URL.id.desc())
        .offset(offset)
        .limit(page_size)
    )
    rows = db.execute(stmt).all()

    items = [
        URLListItem(
            id=url_obj.id,
            original_url=url_obj.original_url,
            short_code=url_obj.short_code,
            short_url=build_short_url(url_obj.short_code, settings),
            created_at=url_obj.created_at,
            expires_at=url_obj.expires_at,
            is_active=url_obj.is_active,
            total_clicks=click_count,
        )
        for url_obj, click_count in rows
    ]

    return PaginatedURLResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def get_url_stats(
    db: Session,
    short_code: str,
    settings: Settings,
) -> URLStatsResponse:
    """Retrieve click count, last access time, and recent click history for a short URL."""
    url_obj = _get_url_by_code(db, short_code)
    if url_obj is None:
        raise URLNotFoundError(short_code)

    aggregate_stmt = select(
        func.count(ClickEvent.id),
        func.max(ClickEvent.clicked_at),
    ).where(ClickEvent.url_id == url_obj.id)
    total_clicks, last_accessed_at = db.execute(aggregate_stmt).one()

    recent_stmt = (
        select(ClickEvent)
        .where(ClickEvent.url_id == url_obj.id)
        .order_by(ClickEvent.clicked_at.desc(), ClickEvent.id.desc())
        .limit(settings.max_recent_clicks)
    )
    recent_events = db.scalars(recent_stmt).all()

    return URLStatsResponse(
        original_url=url_obj.original_url,
        short_code=url_obj.short_code,
        short_url=build_short_url(url_obj.short_code, settings),
        created_at=url_obj.created_at,
        expires_at=url_obj.expires_at,
        is_active=url_obj.is_active,
        is_expired=url_obj.is_expired(),
        total_clicks=total_clicks or 0,
        last_accessed_at=last_accessed_at,
        recent_clicks=[
            ClickEventResponse.model_validate(event) for event in recent_events
        ],
    )


def delete_url(db: Session, short_code: str) -> None:
    """Delete a shortened URL and cascade-delete its click history."""
    url_obj = _get_url_by_code(db, short_code)
    if url_obj is None:
        raise URLNotFoundError(short_code)

    db.delete(url_obj)
    db.commit()
