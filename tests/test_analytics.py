"""Tests for URL analytics endpoint and SQLAlchemy ORM relationships."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.database.models import ClickEvent, URL


def test_analytics_before_and_after_clicks(client: TestClient) -> None:
    """Analytics accurately reflect 0 clicks initially and update after redirects."""
    future = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    create_res = client.post(
        "/api/v1/urls",
        json={
            "original_url": "https://example.com/analytics-target",
            "custom_code": "stats1",
            "expires_at": future,
        },
    )
    assert create_res.status_code == 201

    initial_stats = client.get("/api/v1/urls/stats1/stats")
    assert initial_stats.status_code == 200
    initial_data = initial_stats.json()
    assert initial_data["original_url"] == "https://example.com/analytics-target"
    assert initial_data["short_code"] == "stats1"
    assert initial_data["total_clicks"] == 0
    assert initial_data["last_accessed_at"] is None
    assert initial_data["recent_clicks"] == []
    assert initial_data["is_expired"] is False

    # Trigger two valid redirects.
    assert client.get("/stats1", follow_redirects=False).status_code == 307
    assert client.get("/stats1", follow_redirects=False).status_code == 307

    updated_stats = client.get("/api/v1/urls/stats1/stats")
    assert updated_stats.status_code == 200
    updated_data = updated_stats.json()
    assert updated_data["total_clicks"] == 2
    assert updated_data["last_accessed_at"] is not None
    assert len(updated_data["recent_clicks"]) == 2
    assert updated_data["recent_clicks"][0]["id"] > updated_data["recent_clicks"][1]["id"]


def test_analytics_nonexistent_url_returns_404(client: TestClient) -> None:
    """Requesting analytics for an unknown short code returns 404."""
    response = client.get("/api/v1/urls/missing/stats")
    assert response.status_code == 404


def test_url_and_click_event_orm_relationship(db_session: Session) -> None:
    """SQLAlchemy relationship links URL.clicks and ClickEvent.url cleanly."""
    url_row = URL(
        original_url="https://example.com/orm",
        short_code="ormlink",
    )
    click_one = ClickEvent(url=url_row)
    click_two = ClickEvent(url=url_row)

    db_session.add_all([url_row, click_one, click_two])
    db_session.commit()
    db_session.refresh(url_row)

    assert len(url_row.clicks) == 2
    assert all(click.url.short_code == "ormlink" for click in url_row.clicks)
