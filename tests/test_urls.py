"""Tests for creating, listing, validating, and deleting shortened URLs."""

from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import ClickEvent, URL
from app.services import url_service


def test_create_short_url_success(client: TestClient) -> None:
    """Creating a valid HTTP/HTTPS URL returns 201 and generated metadata."""
    response = client.post(
        "/api/v1/urls",
        json={"original_url": "https://example.com/articles/learning-python"},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["original_url"] == "https://example.com/articles/learning-python"
    assert len(data["short_code"]) == 6
    assert data["short_url"] == f"http://localhost:8000/{data['short_code']}"
    assert data["is_active"] is True
    assert data["expires_at"] is None
    assert "created_at" in data


def test_create_multiple_urls_generates_unique_codes(client: TestClient) -> None:
    """Repeated creations generate distinct short codes."""
    codes = set()
    for index in range(10):
        response = client.post(
            "/api/v1/urls",
            json={"original_url": f"https://example.com/page/{index}"},
        )
        assert response.status_code == 201
        codes.add(response.json()["short_code"])

    assert len(codes) == 10


def test_random_code_collision_retries_safely(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When random generation collides with an existing code, the service retries."""
    first = client.post(
        "/api/v1/urls",
        json={"original_url": "https://example.com/first", "custom_code": "dup123"},
    )
    assert first.status_code == 201

    candidates = iter(["dup123", "fresh9"])
    monkeypatch.setattr(url_service, "generate_random_code", lambda _length: next(candidates))

    second = client.post(
        "/api/v1/urls",
        json={"original_url": "https://example.com/second"},
    )
    assert second.status_code == 201
    assert second.json()["short_code"] == "fresh9"


def test_create_custom_short_code(client: TestClient) -> None:
    """Users can specify an allowed custom alias."""
    future_expiry = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()
    response = client.post(
        "/api/v1/urls",
        json={
            "original_url": "https://example.com/python",
            "custom_code": "learn_python-1",
            "expires_at": future_expiry,
        },
    )

    assert response.status_code == 201
    data = response.json()
    assert data["short_code"] == "learn_python-1"
    assert data["short_url"] == "http://localhost:8000/learn_python-1"
    assert data["expires_at"] is not None


def test_reject_duplicate_custom_code(client: TestClient) -> None:
    """Submitting an already-taken custom code returns 409 Conflict."""
    payload = {
        "original_url": "https://example.com/python",
        "custom_code": "learnpython",
    }
    first = client.post("/api/v1/urls", json=payload)
    assert first.status_code == 201

    duplicate = client.post(
        "/api/v1/urls",
        json={
            "original_url": "https://example.com/another",
            "custom_code": "learnpython",
        },
    )
    assert duplicate.status_code == 409
    assert "already in use" in duplicate.json()["detail"]


@pytest.mark.parametrize("reserved_alias", ["docs", "redoc", "api", "health"])
def test_reject_reserved_custom_codes(client: TestClient, reserved_alias: str) -> None:
    """Custom codes matching reserved application routes are rejected with 400."""
    response = client.post(
        "/api/v1/urls",
        json={
            "original_url": "https://example.com/python",
            "custom_code": reserved_alias,
        },
    )
    assert response.status_code == 400
    assert "reserved" in response.json()["detail"].lower()


@pytest.mark.parametrize(
    "bad_url",
    [
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "ftp://example.com/file.txt",
        "file:///etc/passwd",
        "not-a-url",
        "",
        "https://",
    ],
)
def test_reject_invalid_url_schemes_and_formats(client: TestClient, bad_url: str) -> None:
    """Non-HTTP(S) schemes and malformed URLs are rejected with 422."""
    response = client.post("/api/v1/urls", json={"original_url": bad_url})
    assert response.status_code == 422


@pytest.mark.parametrize(
    "bad_code",
    [
        "ab",  # too short
        "a" * 33,  # too long
        "bad code",  # whitespace
        "bad/code",  # slash
        "bad@code",  # special character
    ],
)
def test_reject_invalid_custom_code_validation(client: TestClient, bad_code: str) -> None:
    """Invalid custom code lengths or characters return 422 Validation Error."""
    response = client.post(
        "/api/v1/urls",
        json={"original_url": "https://example.com", "custom_code": bad_code},
    )
    assert response.status_code == 422


def test_reject_past_expiration_date(client: TestClient) -> None:
    """Expiration timestamps in the past are rejected on creation."""
    past = (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat()
    response = client.post(
        "/api/v1/urls",
        json={"original_url": "https://example.com", "expires_at": past},
    )
    assert response.status_code == 422


def test_list_urls_with_pagination(client: TestClient) -> None:
    """Listing URLs supports pagination and reports accurate total counts."""
    for i in range(5):
        create_res = client.post(
            "/api/v1/urls",
            json={
                "original_url": f"https://example.com/item/{i}",
                "custom_code": f"item_{i}",
            },
        )
        assert create_res.status_code == 201

    page1 = client.get("/api/v1/urls?page=1&page_size=2")
    assert page1.status_code == 200
    body1 = page1.json()
    assert body1["total"] == 5
    assert body1["page"] == 1
    assert body1["page_size"] == 2
    assert body1["total_pages"] == 3
    assert len(body1["items"]) == 2
    assert body1["items"][0]["short_code"] == "item_4"

    page3 = client.get("/api/v1/urls?page=3&page_size=2")
    assert page3.status_code == 200
    body3 = page3.json()
    assert len(body3["items"]) == 1
    assert body3["items"][0]["short_code"] == "item_0"


@pytest.mark.parametrize(
    "query",
    [
        "page=0&page_size=10",
        "page=-1&page_size=10",
        "page=1&page_size=0",
        "page=1&page_size=101",
    ],
)
def test_list_urls_rejects_invalid_pagination(client: TestClient, query: str) -> None:
    """Invalid page or page_size values return 422 Validation Error."""
    response = client.get(f"/api/v1/urls?{query}")
    assert response.status_code == 422


def test_delete_url_and_cascade_clicks(client: TestClient, db_session: Session) -> None:
    """Deleting a URL removes it and cascades deletion to its ClickEvent rows."""
    create_res = client.post(
        "/api/v1/urls",
        json={"original_url": "https://example.com/to-delete", "custom_code": "delme"},
    )
    assert create_res.status_code == 201
    url_id = create_res.json()["id"]

    # Generate two valid clicks before deleting.
    assert client.get("/delme", follow_redirects=False).status_code == 307
    assert client.get("/delme", follow_redirects=False).status_code == 307

    clicks_before = db_session.scalars(
        select(ClickEvent).where(ClickEvent.url_id == url_id)
    ).all()
    assert len(clicks_before) == 2

    delete_res = client.delete("/api/v1/urls/delme")
    assert delete_res.status_code == 200
    assert delete_res.json()["short_code"] == "delme"

    # Confirm URL and its ClickEvent records are both gone.
    assert db_session.scalar(select(URL).where(URL.id == url_id)) is None
    clicks_after = db_session.scalars(
        select(ClickEvent).where(ClickEvent.url_id == url_id)
    ).all()
    assert len(clicks_after) == 0

    assert client.get("/delme", follow_redirects=False).status_code == 404


def test_delete_nonexistent_url_returns_404(client: TestClient) -> None:
    """Deleting a short code that does not exist returns 404."""
    response = client.delete("/api/v1/urls/doesnotexist")
    assert response.status_code == 404
