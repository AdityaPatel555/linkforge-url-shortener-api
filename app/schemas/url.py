"""Pydantic v2 schemas for LinkForge URL endpoints.

Pydantic schemas define the exact shape of data entering and leaving the API:
- Request schemas validate user input before it reaches business logic.
- Response schemas control what fields are serialized back to the client.
"""

from datetime import datetime, timezone
import re
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

SHORT_CODE_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")
ALLOWED_URL_SCHEMES = frozenset({"http", "https"})
MAX_URL_LENGTH = 2048


def validate_http_url(value: str) -> str:
    """Validate that a URL uses http/https, has a host, and contains no whitespace."""
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("URL must not be empty.")
    if len(cleaned) > MAX_URL_LENGTH:
        raise ValueError(f"URL must not exceed {MAX_URL_LENGTH} characters.")
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("URL must not contain whitespace characters.")

    parsed = urlsplit(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in ALLOWED_URL_SCHEMES:
        raise ValueError("Only HTTP and HTTPS URLs are allowed.")
    if not parsed.netloc or not parsed.hostname:
        raise ValueError("URL must include a valid domain or hostname.")

    # Normalize the scheme to lowercase while preserving the rest of the URL.
    if parsed.scheme != scheme:
        cleaned = f"{scheme}{cleaned[len(parsed.scheme):]}"
    return cleaned


class URLCreate(BaseModel):
    """Request payload for creating a shortened URL."""

    original_url: str = Field(
        ...,
        description="Destination URL to shorten. Must begin with http:// or https://.",
        examples=["https://example.com/articles/learning-python-backend-development"],
    )
    custom_code: str | None = Field(
        default=None,
        description=(
            "Optional custom alias (3-32 characters: letters, numbers, hyphens, "
            "and underscores only)."
        ),
        examples=["learnpython"],
    )
    expires_at: datetime | None = Field(
        default=None,
        description="Optional future UTC expiration timestamp in ISO-8601 format.",
        examples=["2030-01-01T00:00:00Z"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "original_url": "https://example.com/articles/python",
                    "custom_code": "learnpython",
                    "expires_at": "2030-01-01T00:00:00Z",
                }
            ]
        }
    )

    @field_validator("original_url")
    @classmethod
    def check_original_url(cls, value: str) -> str:
        """Ensure submitted URL is a valid HTTP or HTTPS URL."""
        return validate_http_url(value)

    @field_validator("custom_code")
    @classmethod
    def check_custom_code(cls, value: str | None) -> str | None:
        """Ensure optional custom alias meets length and character rules."""
        if value is None:
            return None
        cleaned = value.strip()
        if not (3 <= len(cleaned) <= 32):
            raise ValueError("Custom code must be between 3 and 32 characters long.")
        if not SHORT_CODE_PATTERN.fullmatch(cleaned):
            raise ValueError(
                "Custom code may only contain letters, numbers, hyphens (-), and underscores (_)."
            )
        return cleaned

    @field_validator("expires_at")
    @classmethod
    def check_expires_at(cls, value: datetime | None) -> datetime | None:
        """Normalize expiration timestamp to UTC and ensure it is in the future."""
        if value is None:
            return None
        normalized = (
            value.replace(tzinfo=timezone.utc)
            if value.tzinfo is None
            else value.astimezone(timezone.utc)
        )
        if normalized <= datetime.now(timezone.utc):
            raise ValueError("Expiration timestamp must be in the future.")
        return normalized


class URLResponse(BaseModel):
    """Response payload returned when a shortened URL is created."""

    id: int
    original_url: str
    short_code: str
    short_url: str
    created_at: datetime
    expires_at: datetime | None
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


class URLListItem(URLResponse):
    """Summary representation of a URL inside a paginated list."""

    total_clicks: int


class PaginatedURLResponse(BaseModel):
    """Paginated collection of shortened URLs."""

    items: list[URLListItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class ClickEventResponse(BaseModel):
    """Represents one recorded redirect visit."""

    id: int
    clicked_at: datetime

    model_config = ConfigDict(from_attributes=True)


class URLStatsResponse(BaseModel):
    """Detailed analytics payload for a shortened URL."""

    original_url: str
    short_code: str
    short_url: str
    created_at: datetime
    expires_at: datetime | None
    is_active: bool
    is_expired: bool
    total_clicks: int
    last_accessed_at: datetime | None
    recent_clicks: list[ClickEventResponse]


class DeleteURLResponse(BaseModel):
    """Confirmation payload returned after deleting a short URL."""

    message: str
    short_code: str


class ErrorResponse(BaseModel):
    """Consistent error body returned by LinkForge API endpoints."""

    detail: str
