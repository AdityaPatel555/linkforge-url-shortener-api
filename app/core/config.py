"""Application settings loaded from environment variables.

Keeping configuration in one central module avoids hardcoded paths or URLs
scattered across the codebase. In production or testing, values can be
overridden using environment variables without editing Python code.
"""

from dataclasses import dataclass
from functools import lru_cache
import os


@dataclass(frozen=True)
class Settings:
    """Immutable configuration settings for LinkForge."""

    app_name: str
    app_version: str
    base_url: str
    database_url: str
    short_code_length: int
    max_recent_clicks: int
    reserved_codes: frozenset[str]


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings read from environment variables."""
    return Settings(
        app_name=os.getenv("LINKFORGE_APP_NAME", "LinkForge — URL Shortener API"),
        app_version="1.0.0",
        base_url=os.getenv("LINKFORGE_BASE_URL", "http://localhost:8000").rstrip("/"),
        database_url=os.getenv("LINKFORGE_DATABASE_URL", "sqlite:///./linkforge.db"),
        short_code_length=int(os.getenv("LINKFORGE_SHORT_CODE_LENGTH", "6")),
        max_recent_clicks=int(os.getenv("LINKFORGE_MAX_RECENT_CLICKS", "20")),
        # Single-segment paths used by FastAPI / browsers that cannot be used as short codes.
        reserved_codes=frozenset(
            {
                "api",
                "docs",
                "redoc",
                "openapi.json",
                "health",
                "favicon.ico",
                "static",
                "admin",
            }
        ),
    )
