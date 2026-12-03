"""SQLAlchemy 2.0 ORM models for LinkForge.

Tables:
- urls: Stores each shortened link, its target destination, and optional expiry.
- click_events: Stores one row per successful redirect for accurate analytics.
"""

from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, String, TypeDecorator
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


def utc_now() -> datetime:
    """Return the current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator[datetime]):
    """Store datetimes in UTC and always return timezone-aware UTC datetimes.

    SQLite stores timestamps as plain strings without timezone offsets. Without
    this decorator, SQLAlchemy returns naive datetimes on read, which raises a
    TypeError when compared against timezone-aware datetimes.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(
        self,
        value: datetime | None,
        dialect: Dialect,
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)

    def process_result_value(
        self,
        value: datetime | None,
        dialect: Dialect,
    ) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class URL(Base):
    """Represents a shortened URL record in the `urls` table."""

    __tablename__ = "urls"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    original_url: Mapped[str] = mapped_column(String(2048), nullable=False)
    short_code: Mapped[str] = mapped_column(
        String(50),
        unique=True,
        index=True,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        default=utc_now,
        nullable=False,
        index=True,
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        UTCDateTime(),
        nullable=True,
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # One-to-many relationship: one URL can have many ClickEvent rows.
    # cascade="all, delete-orphan" + passive_deletes=True ensures deleting a URL
    # removes all associated clicks via SQLite's ON DELETE CASCADE or ORM cleanup.
    clicks: Mapped[list["ClickEvent"]] = relationship(
        back_populates="url",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )

    def is_expired(self, at_time: datetime | None = None) -> bool:
        """Return True if this URL has an expiration timestamp in the past."""
        if self.expires_at is None:
            return False
        reference_time = at_time or utc_now()
        return self.expires_at <= reference_time

    def __repr__(self) -> str:
        return f"<URL(id={self.id}, short_code={self.short_code!r})>"


class ClickEvent(Base):
    """Represents a single successful redirect visit to a shortened URL."""

    __tablename__ = "click_events"
    __table_args__ = (
        Index("ix_click_events_url_id_clicked_at", "url_id", "clicked_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    url_id: Mapped[int] = mapped_column(
        ForeignKey("urls.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    clicked_at: Mapped[datetime] = mapped_column(
        UTCDateTime(),
        default=utc_now,
        nullable=False,
        index=True,
    )

    url: Mapped["URL"] = relationship(back_populates="clicks")

    def __repr__(self) -> str:
        return f"<ClickEvent(id={self.id}, url_id={self.url_id}, clicked_at={self.clicked_at})>"
