# LinkForge — URL Shortener API

**LinkForge** is a personal backend engineering learning project (my second software development project after *Weatherly*), focused entirely on backend architecture, RESTful API design, relational database modeling, and automated testing.

It takes a long `http://` or `https://` URL, generates a short code (or validates a user-chosen custom alias), stores it in SQLite, redirects visitors via HTTP `307`, and records click events for real-time analytics.

> **Educational Scope Note:** This version does not implement user authentication or API keys. All URL management, listing, analytics, and deletion endpoints are publicly accessible for learning and local testing.

---

## Features

- **URL Shortening (`POST /api/v1/urls`)**: Validates HTTP/HTTPS URLs, rejects unsafe schemes (`javascript:`, `data:`, `ftp:`, etc.), and generates cryptographically random 6-character Base62 short codes with collision detection and retry handling.
- **Custom Aliases**: Optional user-defined `custom_code` (3–32 characters: alphanumeric, `-`, `_`), with conflict detection (`409 Conflict`) and protection against reserved routes (`docs`, `redoc`, `api`, `health`, etc.).
- **Expiration Support**: Optional future UTC `expires_at` timestamp. Expired links refuse to redirect (`410 Gone`) and do not count toward click analytics.
- **HTTP Redirects (`GET /{short_code}`)**: Issues an HTTP `307 Temporary Redirect` to the original URL and records a click event.
- **Click Analytics (`GET /api/v1/urls/{short_code}/stats`)**: Computes total clicks, last accessed timestamp, expiration status, and recent click history directly from SQLite.
- **Paginated Listing (`GET /api/v1/urls`)**: Lists stored URLs newest-first with `page`, `page_size`, `total`, and `total_pages`.
- **URL Deletion (`DELETE /api/v1/urls/{short_code}`)**: Deletes a short URL and automatically removes its associated click events via foreign-key cascade.
- **Interactive OpenAPI Docs**: Built-in Swagger UI (`/docs`) and ReDoc (`/redoc`).

---

## Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Language | Python 3.11+ | Core runtime and standard library (`secrets`, `urllib.parse`, `datetime`) |
| Web Framework | FastAPI | Routing, dependency injection, OpenAPI/Swagger generation |
| ASGI Server | Uvicorn | Runs the FastAPI application locally |
| ORM | SQLAlchemy 2.0 (sync) | Models, relationships, queries, and session lifecycle |
| Database | SQLite | Lightweight file-based relational database |
| Validation | Pydantic v2 | Request validation and response serialization |
| Testing | Pytest + HTTPX | Automated API and database integration tests via `TestClient` |

---

## Architecture Overview

LinkForge separates HTTP routing, validation, business logic, and database persistence into distinct layers:

```text
HTTP Request
   │
   ▼
app/routers/          -> HTTP endpoints, status codes, query/path params
   │  (depends on schemas + get_db + get_settings)
   ▼
app/schemas/          -> Pydantic request validation & response models
   │
   ▼
app/services/         -> Core business logic (code generation, expiry, analytics)
   │
   ▼
app/database/         -> SQLAlchemy 2.0 engine, sessions, ORM models & SQLite PRAGMA
```

- **`app/core/config.py`**: Loads configuration from environment variables (`LINKFORGE_BASE_URL`, `LINKFORGE_DATABASE_URL`, etc.) so paths and host URLs are never hardcoded.
- **`app/core/exceptions.py`**: Defines domain exceptions (`URLNotFoundError`, `DuplicateShortCodeError`, `ExpiredURLError`, etc.) translated to consistent JSON errors by global handlers in `app/main.py`.
- **`app/routers/urls.py` & `app/routers/redirects.py`**: Keep endpoints thin—specific routes (`/api/v1/urls`, `/health`) are registered before the dynamic `/{short_code}` redirect route so API paths are never shadowed.

---

## Database Schema & Relationships

LinkForge uses two relational tables in SQLite with a **one-to-many** relationship (`1 URL -> many ClickEvents`):

### 1. `urls` Table (`URL` model)

| Column | Type | Constraints / Indexes | Description |
|---|---|---|---|
| `id` | `INTEGER` | Primary Key, Autoincrement | Internal unique row ID |
| `original_url` | `VARCHAR(2048)` | `NOT NULL` | Validated HTTP/HTTPS destination URL |
| `short_code` | `VARCHAR(50)` | `UNIQUE`, `INDEX`, `NOT NULL` | Generated code or custom alias |
| `created_at` | `DATETIME` (UTC) | `INDEX`, `NOT NULL` | Creation timestamp in UTC |
| `expires_at` | `DATETIME` (UTC) | `INDEX`, `NULLABLE` | Optional expiration timestamp in UTC |
| `is_active` | `BOOLEAN` | `NOT NULL`, default `True` | Active flag for the link |

### 2. `click_events` Table (`ClickEvent` model)

| Column | Type | Constraints / Indexes | Description |
|---|---|---|---|
| `id` | `INTEGER` | Primary Key, Autoincrement | Unique click event ID |
| `url_id` | `INTEGER` | `FOREIGN KEY (urls.id) ON DELETE CASCADE`, `INDEX`, `NOT NULL` | References the parent URL |
| `clicked_at` | `DATETIME` (UTC) | `INDEX`, `NOT NULL` | UTC timestamp of the successful redirect |

A composite index `(url_id, clicked_at)` speeds up analytics queries (`COUNT`, `MAX`, and recent click lookups). SQLite disables foreign-key enforcement by default, so `app/database/connection.py` executes `PRAGMA foreign_keys=ON` on every connection. Combined with SQLAlchemy's `cascade="all, delete-orphan"` and `passive_deletes=True`, deleting a row from `urls` automatically deletes all of its child rows in `click_events`.

---

## Installation & Setup

1. **Navigate to the project directory**:
   ```bash
   cd linkforge
   ```

2. **Create and activate a virtual environment**:
   ```bash
   # Windows (PowerShell)
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1

   # macOS / Linux
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

4. *(Optional)* **Configure environment variables**:
   Copy `.env.example` to `.env` or set environment variables in your shell:
   - `LINKFORGE_BASE_URL` (default: `http://localhost:8000`)
   - `LINKFORGE_DATABASE_URL` (default: `sqlite:///./linkforge.db`)
   - `LINKFORGE_SHORT_CODE_LENGTH` (default: `6`)
   - `LINKFORGE_MAX_RECENT_CLICKS` (default: `20`)

---

## Running the API

Start the development server with Uvicorn from inside `linkforge/`:

```bash
uvicorn app.main:app --reload
```

- API base URL: `http://localhost:8000`
- Health check: `http://localhost:8000/health`
- Swagger UI (interactive docs): `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

---

## Running Automated Tests

Tests use an isolated temporary SQLite database per test (`tmp_path`) via FastAPI dependency overrides, so your development database (`linkforge.db`) is never touched.

Run the full test suite from inside `linkforge/`:

```bash
pytest -v
```

---

## API Endpoints

| Method | Endpoint | Success Status | Purpose |
|---|---|---|---|
| `POST` | `/api/v1/urls` | `201 Created` | Create a new short URL (random or custom code) |
| `GET` | `/{short_code}` | `307 Temporary Redirect` | Redirect to original URL and record a click |
| `GET` | `/api/v1/urls` | `200 OK` | List stored URLs with pagination |
| `GET` | `/api/v1/urls/{short_code}/stats` | `200 OK` | View click analytics and recent click history |
| `DELETE` | `/api/v1/urls/{short_code}` | `200 OK` | Delete a short URL and its click events |
| `GET` | `/health` | `200 OK` | Check API process health |

### Error Status Codes

- `400 Bad Request`: Reserved short code or unsafe URL scheme.
- `404 Not Found`: Short code does not exist.
- `409 Conflict`: Custom short code is already taken.
- `410 Gone`: Short URL exists but has expired.
- `422 Unprocessable Entity`: Request body or query parameter validation failure.
- `500 Internal Server Error`: Unexpected server error (internal details hidden).

---

## Example Requests & Responses

### 1. Create a Short URL

**Request:**
```bash
curl -X POST http://localhost:8000/api/v1/urls \
  -H "Content-Type: application/json" \
  -d '{
    "original_url": "https://example.com/articles/learning-python-backend-development",
    "custom_code": "learnpython",
    "expires_at": "2030-01-01T00:00:00Z"
  }'
```

**Response (`201 Created`):**
```json
{
  "id": 1,
  "original_url": "https://example.com/articles/learning-python-backend-development",
  "short_code": "learnpython",
  "short_url": "http://localhost:8000/learnpython",
  "created_at": "2026-12-03T03:15:00Z",
  "expires_at": "2030-01-01T00:00:00Z",
  "is_active": true
}
```

### 2. Redirect to Original URL

**Request:**
```bash
curl -i http://localhost:8000/learnpython
```

**Response (`307 Temporary Redirect`):**
```http
HTTP/1.1 307 Temporary Redirect
location: https://example.com/articles/learning-python-backend-development
```

### 3. View Analytics

**Request:**
```bash
curl http://localhost:8000/api/v1/urls/learnpython/stats
```

**Response (`200 OK`):**
```json
{
  "original_url": "https://example.com/articles/learning-python-backend-development",
  "short_code": "learnpython",
  "short_url": "http://localhost:8000/learnpython",
  "created_at": "2026-12-03T03:15:00Z",
  "expires_at": "2030-01-01T00:00:00Z",
  "is_active": true,
  "is_expired": false,
  "total_clicks": 1,
  "last_accessed_at": "2026-12-03T03:16:10Z",
  "recent_clicks": [
    {
      "id": 1,
      "clicked_at": "2026-12-03T03:16:10Z"
    }
  ]
}
```

### 4. List URLs (Paginated)

**Request:**
```bash
curl "http://localhost:8000/api/v1/urls?page=1&page_size=10"
```

### 5. Delete a URL

**Request:**
```bash
curl -X DELETE http://localhost:8000/api/v1/urls/learnpython
```

**Response (`200 OK`):**
```json
{
  "message": "Short URL deleted successfully.",
  "short_code": "learnpython"
}
```

---

## Concepts I Learned

Building LinkForge reinforced key backend engineering concepts (explored in deeper detail inside [LEARNING_NOTES.md](LEARNING_NOTES.md)):

1. **REST APIs & HTTP Semantics**: Designing resource-oriented endpoints (`/api/v1/urls`) and returning accurate status codes (`201`, `307`, `400`, `404`, `409`, `410`, `422`, `500`).
2. **Why FastAPI**: Automatic data validation, dependency injection, type-driven code, and out-of-the-box Swagger/ReDoc documentation.
3. **SQLAlchemy 2.0 ORM**: Mapping Python classes (`URL`, `ClickEvent`) to SQL tables using `Mapped` and `mapped_column`, plus querying with `select()`, `func.count()`, and `outerjoin()`.
4. **Relational Modeling & Cascades**: Linking `urls` and `click_events` with a foreign key, enabling SQLite `PRAGMA foreign_keys=ON`, and configuring cascade deletes.
5. **Database Sessions**: Scoping one session per HTTP request using `yield` inside `get_db()` so connections are always closed cleanly.
6. **Pydantic Schemas**: Separating API input/output shapes (`URLCreate`, `URLResponse`, `URLStatsResponse`) from database models and validating URLs safely.
7. **Dependency Injection**: Using `Depends(get_db)` and `Depends(get_settings)` to keep routes clean and make test database overrides effortless.
8. **HTTP Redirects & Security**: Returning `307 Temporary Redirect` (so clients keep hitting the shortener and analytics stay accurate) and blocking `javascript:`/`data:` URLs.
9. **Click Tracking**: Storing immutable `ClickEvent` rows in a separate table instead of a single counter column, enabling timestamps and recent click history.
10. **Automated Testing with Pytest**: Using `TestClient`, temporary `tmp_path` SQLite databases, and `dependency_overrides` to test happy paths, edge cases, and error codes safely.

---

## Known Limitations

- **No Authentication**: Management (`POST`, `GET /api/v1/urls`, `DELETE`) and analytics endpoints are publicly accessible in this educational version.
- **SQLite Concurrency**: SQLite uses file-level write locks, which is ideal for learning and single-instance apps but would be replaced by PostgreSQL for high-concurrency production traffic.
- **No Rate Limiting**: Public creation and redirect endpoints do not yet throttle abusive request bursts.
- **Synchronous Click Writes**: Recording each click commits to SQLite during the redirect request; high-scale services typically offload click logging to background queues.
- **Expired Links Stay in Storage**: Expired links are blocked at redirect time (`410 Gone`) rather than purged automatically by a scheduled cleanup job.
