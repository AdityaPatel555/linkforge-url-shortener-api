"""Tests for short URL redirect behavior, expiration checks, and click recording."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import ClickEvent, URL


def test_redirect_to_original_url_returns_307(client: TestClient) -> None:
    """Valid short codes return HTTP 307 with the original URL in Location."""
    target = "https://example.com/articles/python-backend"
    create_res = client.post(
        "/api/v1/urls",
        json={"original_url": target, "custom_code": "pyguide"},
    )
    assert create_res.status_code == 201

    redirect_res = client.get("/pyguide", follow_redirects=False)
    assert redirect_res.status_code == 307
    assert redirect_res.headers["location"] == target


def test_redirect_nonexistent_code_returns_404(client: TestClient) -> None:
    """Unknown short codes return HTTP 404."""
    response = client.get("/unknown99", follow_redirects=False)
    assert response.status_code == 404
    assert "not found" in response.json()["detail"].lower()


def test_expired_url_returns_410_and_does_not_record_click(
    client: TestClient,
    db_session: Session,
) -> None:
    """Expired URLs refuse to redirect (410 Gone) and record zero clicks."""
    expired_row = URL(
        original_url="https://example.com/old-offer",
        short_code="expired1",
        expires_at=datetime.now(timezone.utc) - timedelta(minutes=10),
        is_active=True,
    )
    db_session.add(expired_row)
    db_session.commit()

    response = client.get("/expired1", follow_redirects=False)
    assert response.status_code == 410
    assert "expired" in response.json()["detail"].lower()

    click_count = db_session.scalar(
        select(func.count(ClickEvent.id)).where(ClickEvent.url_id == expired_row.id)
    )
    assert click_count == 0


def test_redirect_defense_in_depth_blocks_unsafe_stored_scheme(
    client: TestClient,
    db_session: Session,
) -> None:
    """Even if an unsafe scheme existed in the DB, redirect blocks it."""
    unsafe_row = URL(
        original_url="javascript:alert('xss')",
        short_code="xss123",
        is_active=True,
    )
    db_session.add(unsafe_row)
    db_session.commit()

    response = client.get("/xss123", follow_redirects=False)
    assert response.status_code == 400
    assert "unsafe" in response.json()["detail"].lower()


def test_successful_redirects_record_click_events(
    client: TestClient,
    db_session: Session,
) -> None:
    """Each successful redirect inserts one ClickEvent linked to the URL."""
    create_res = client.post(
        "/api/v1/urls",
        json={"original_url": "https://example.com/track", "custom_code": "trackme"},
    )
    assert create_res.status_code == 201
    url_id = create_res.json()["id"]

    for _ in range(3):
        res = client.get("/trackme", follow_redirects=False)
        assert res.status_code == 307

    clicks = db_session.scalars(
        select(ClickEvent).where(ClickEvent.url_id == url_id)
    ).all()
    assert len(clicks) == 3
    assert all(click.url_id == url_id for click in clicks)
    assert all(click.clicked_at.tzinfo is not None for click in clicks)
