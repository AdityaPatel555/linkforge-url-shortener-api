"""Domain-specific exceptions for the LinkForge service layer.

Separating service exceptions from HTTP status codes keeps business logic
independent of FastAPI. Routers or global exception handlers translate these
domain errors into consistent HTTP responses.
"""


class LinkForgeError(Exception):
    """Base exception for domain errors in LinkForge."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        self.message = message
        self.status_code = status_code
        super().__init__(message)


class URLNotFoundError(LinkForgeError):
    """Raised when a short code does not exist in the database."""

    def __init__(self, short_code: str) -> None:
        super().__init__(
            message=f"Short URL '{short_code}' was not found.",
            status_code=404,
        )


class DuplicateShortCodeError(LinkForgeError):
    """Raised when a requested custom short code is already taken."""

    def __init__(self, short_code: str) -> None:
        super().__init__(
            message=f"Custom short code '{short_code}' is already in use.",
            status_code=409,
        )


class ReservedShortCodeError(LinkForgeError):
    """Raised when a custom short code conflicts with a reserved API route."""

    def __init__(self, short_code: str) -> None:
        super().__init__(
            message=f"Short code '{short_code}' is reserved and cannot be used.",
            status_code=400,
        )


class ExpiredURLError(LinkForgeError):
    """Raised when a short URL exists but has passed its expiration time."""

    def __init__(self, short_code: str) -> None:
        super().__init__(
            message=f"Short URL '{short_code}' has expired.",
            status_code=410,
        )


class UnsafeURLError(LinkForgeError):
    """Raised when a target URL uses a disallowed or unsafe scheme."""

    def __init__(self) -> None:
        super().__init__(
            message="Target URL uses an unsafe or unsupported scheme.",
            status_code=400,
        )


class ShortCodeGenerationError(LinkForgeError):
    """Raised when the service cannot generate a unique short code after retries."""

    def __init__(self) -> None:
        super().__init__(
            message="Could not generate a unique short code. Please try again.",
            status_code=500,
        )
