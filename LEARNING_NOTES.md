# LinkForge — Backend Engineering Learning Notes & Interview Prep

This companion guide explains every core backend concept used in **LinkForge** in plain language, followed by 10 interview-style questions directly tied to the actual codebase.

---

## Part 1: Core Backend Concepts Explained

### 1. What Are REST APIs?
A **REST API** (Representational State Transfer) lets programs talk to each other over HTTP using predictable URLs (called *resources*) and standard HTTP methods:
- `POST /api/v1/urls` → **Create** a new URL resource (`201 Created`).
- `GET /api/v1/urls` → **Read** a list of URL resources (`200 OK`).
- `DELETE /api/v1/urls/{short_code}` → **Delete** a URL resource (`200 OK`).

Instead of returning HTML pages for humans, a REST API returns structured **JSON** data and uses **HTTP status codes** (`200`, `201`, `404`, `409`, `422`, etc.) to tell the caller what happened.

### 2. Why FastAPI Is Used
FastAPI is a modern Python web framework built around **Python type hints**:
- You write normal typed functions, and FastAPI automatically parses JSON, validates types, converts responses to JSON, and generates interactive **Swagger UI** (`/docs`) and **ReDoc** (`/redoc`) documentation.
- It keeps boilerplate minimal while teaching industry-standard patterns like Dependency Injection.

### 3. What SQLAlchemy Does
**SQLAlchemy** is an **ORM (Object-Relational Mapper)** and SQL toolkit.
- Instead of writing raw SQL strings everywhere (`"INSERT INTO urls ..."`), you define Python classes (`URL`, `ClickEvent` in `app/database/models.py`) that map to database tables.
- SQLAlchemy translates Python operations (`db.add(...)`, `select(URL)`, `db.delete(...)`) into parameterized SQL queries—which also protects against **SQL injection** automatically.

### 4. How the `urls` and `click_events` Tables Relate
This is a **one-to-many relationship**:
- One row in `urls` (e.g., `id=1`, `short_code="learnpython"`) can have **zero, one, or many** rows in `click_events`.
- Each row in `click_events` stores `url_id`, a **foreign key** pointing back to `urls.id`.
- On the SQL side, `ForeignKey("urls.id", ondelete="CASCADE")` (with SQLite's `PRAGMA foreign_keys=ON`) guarantees that a `ClickEvent` cannot point to a non-existent `URL`, and deleting a `URL` automatically deletes its clicks.

### 5. How Database Sessions Work
A **Session** (`SessionLocal()` in `app/database/connection.py`) is a short-lived workspace for one unit of database work (usually one HTTP request):
1. A session opens at the start of the request.
2. Changes are staged (`db.add(...)`) and saved (`db.commit()`), or undone (`db.rollback()`) if an error occurs.
3. The session is closed in `finally: db.close()` so database connections never leak.

### 6. What Pydantic Schemas Are
**Pydantic schemas** (`app/schemas/url.py`) are contracts for API inputs and outputs, separate from database models:
- `URLCreate` checks that `original_url` starts with `http://` or `https://`, `custom_code` only uses safe characters, and `expires_at` is in the future.
- `URLResponse` and `URLStatsResponse` define the exact JSON returned to callers, preventing internal database columns or secrets from leaking accidentally.

### 7. How Dependency Injection Works in FastAPI
In `app/routers/urls.py`, route functions declare:
```python
db: Session = Depends(get_db)
settings: Settings = Depends(get_settings)
```
Instead of the route manually creating a database connection, FastAPI **injects** one before calling the route and cleans it up afterward. The huge advantage is **testability**: in `tests/conftest.py`, we replace `get_db` with `_override_get_db` using `app.dependency_overrides`, pointing the entire API at a temporary test database without changing a single line of application code.

### 8. How an HTTP Redirect Works
When a browser or client requests `GET /learnpython`:
1. `app/routers/redirects.py` resolves `learnpython` to `https://example.com/articles/python`.
2. FastAPI returns status **`307 Temporary Redirect`** with a `Location` HTTP header pointing to the destination.
3. The browser automatically navigates to the `Location` URL.

We use `307` instead of `301 Permanent Redirect` because browsers cache `301` redirects aggressively and stop asking our server on future visits—which would break click tracking and expiration checks!

### 9. How Click Tracking Is Implemented
Rather than storing a single `click_count` integer column on `urls`, LinkForge stores each valid visit as its own row in `click_events`:
- When `resolve_and_track_redirect()` confirms the link exists, is active, is not expired, and has a safe HTTP/HTTPS scheme, it inserts a `ClickEvent(url_id=url_obj.id, clicked_at=utc_now())`.
- Invalid (`404`) and expired (`410`) requests raise errors *before* inserting a click, so analytics are never polluted.
- Storing individual click events lets `GET /api/v1/urls/{short_code}/stats` report both `total_clicks`, `last_accessed_at`, and `recent_clicks`.

### 10. How Pytest Tests the Endpoints
Pytest runs automated checks using FastAPI's `TestClient` (powered by `httpx`):
- For every test function, the `db_session` fixture in `tests/conftest.py` creates a brand-new SQLite database inside `tmp_path` (a temporary folder Pytest manages).
- `TestClient` sends real HTTP requests (`client.post(...)`, `client.get(..., follow_redirects=False)`, `client.delete(...)`) through the entire FastAPI stack—routing, Pydantic validation, service logic, and SQLite—and asserts both status codes and JSON payloads.

---

## Part 2: 10 Implementation Interview Questions & Answers

### Q1. Why did you separate `app/routers/`, `app/services/`, `app/schemas/`, and `app/database/` instead of putting all code in `main.py`?
**Answer:** Separation of concerns keeps each layer focused on one responsibility: routers handle HTTP transport, schemas handle validation/serialization, services contain business rules (code generation, expiry checks, analytics), and the database module handles persistence. This prevents duplicated logic, makes bugs easier to isolate, and lets you test or reuse business logic independently of HTTP.

### Q2. Why does LinkForge return HTTP `307 Temporary Redirect` instead of `301 Moved Permanently`?
**Answer:** Browsers cache `301` responses permanently and bypass the shortener on repeat visits. Returning `307` tells clients to re-check our server each time (and preserves the HTTP method), allowing LinkForge to accurately record every click and enforce link expiration immediately when `expires_at` passes.

### Q3. How do you guarantee generated short codes are unique, even under concurrent requests?
**Answer:** First, `generate_random_code()` uses `secrets.choice` over a 62-character Base62 alphabet ($62^6 \approx 56.8$ billion combinations). Second, `_create_random_short_url()` checks the database for existing codes, skips reserved route names, and wraps `db.commit()` in a `try/except IntegrityError` retry loop. Even if two requests pick the same random code at the exact same millisecond, SQLite's `UNIQUE` constraint on `urls.short_code` rejects the second insert, and the service rolls back and retries with a fresh code.

### Q4. Why is `secrets.choice` used instead of Python's `random.choice`?
**Answer:** `random` uses a predictable Mersenne Twister pseudorandom generator meant for simulations, not security. `secrets` uses the operating system's cryptographically secure random source, making generated short codes unpredictable so outsiders cannot easily guess newly created links.

### Q5. Why did you create a separate `click_events` table instead of just adding a `clicks` integer column to `urls`?
**Answer:** A counter column only answers "how many clicks happened?" A separate `click_events` table records *when* each visit occurred (`clicked_at`), allowing LinkForge to compute `total_clicks`, `last_accessed_at`, and `recent_clicks`—and easily extend analytics later (e.g., clicks per day) without losing historical data.

### Q6. In SQLite, adding `ondelete="CASCADE"` to a `ForeignKey` is not enough by itself. What extra step did LinkForge take and why?
**Answer:** SQLite disables foreign-key constraint enforcement by default on every connection. In `app/database/connection.py`, LinkForge attaches an event listener (`@event.listens_for(db_engine, "connect")`) that runs `PRAGMA foreign_keys=ON` whenever a SQLite connection opens. Alongside SQLAlchemy's `cascade="all, delete-orphan"` and `passive_deletes=True`, this guarantees that deleting a `URL` removes all child `ClickEvent` rows cleanly.

### Q7. How does LinkForge prevent `TypeError: can't compare offset-naive and offset-aware datetimes` with SQLite?
**Answer:** SQLite stores timestamps as plain strings without timezone offsets, so SQLAlchemy normally returns naive `datetime` objects when reading them back. LinkForge implements a custom `UTCDateTime(TypeDecorator)` in `app/database/models.py` that normalizes incoming datetimes to UTC on write and attaches `tzinfo=timezone.utc` on read, keeping all timestamp comparisons strictly UTC-aware.

### Q8. How does LinkForge protect users from XSS or open-redirect abuse with dangerous URL schemes?
**Answer:** Input validation in `app/schemas/url.py` (`validate_http_url`) parses submitted URLs with `urllib.parse.urlsplit` and accepts only `http` or `https` with a valid host, rejecting `javascript:`, `data:`, `file:`, and `ftp:`. As defense-in-depth, `resolve_and_track_redirect()` re-validates the stored URL scheme before issuing any `RedirectResponse`.

### Q9. Why must `urls.router` be registered before `redirects.router` in `app/main.py`?
**Answer:** `redirects.router` defines `GET /{short_code}`, a dynamic wildcard path at the root level. Registering `/health` and `/api/v1/urls` first ensures FastAPI matches system and API routes before treating a path segment as a short code—and `reserved_codes` in `app/core/config.py` blocks users from registering custom aliases like `docs`, `redoc`, `api`, or `health`.

### Q10. How do your Pytest tests avoid modifying or deleting the development database (`linkforge.db`)?
**Answer:** First, `tests/conftest.py` sets `LINKFORGE_DATABASE_URL="sqlite:///:memory:"` before importing `app.main`. Second, the `db_session` fixture creates a brand-new temporary SQLite file inside Pytest's `tmp_path` for each test, and the `client` fixture uses `test_app.dependency_overrides[get_db]` to inject that temporary session into every API route. When the test ends, the temporary tables are dropped and the engine is disposed.
