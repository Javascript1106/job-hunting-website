"""Shared HTTP middleware configuration for the PathForge API."""

from urllib.parse import urlparse

from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware


# The largest supported user payload is a 5 MB document encoded as base64.
# Eight MB leaves room for JSON framing while rejecting unexpectedly large
# browser requests before FastAPI allocates and validates the full model.
MAX_REQUEST_BODY_BYTES = 8 * 1024 * 1024


def validate_production_origins(origins):
    """Reject unsafe or ambiguous production origin configuration."""
    validated = []
    for value in origins:
        origin = str(value or "").strip().rstrip("/")
        parsed = urlparse(origin)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path not in {"", "/"}
            or parsed.params
            or parsed.query
            or parsed.fragment
            or "*" in origin
        ):
            raise ValueError(
                "PATHFORGE_ALLOWED_ORIGINS must contain exact HTTPS origins"
            )
        normalized = f"https://{parsed.hostname}"
        if parsed.port:
            normalized += f":{parsed.port}"
        if normalized not in validated:
            validated.append(normalized)
    return validated


def trusted_hosts_from_origins(origins):
    """Return exact hostnames suitable for TrustedHostMiddleware."""
    hosts = []
    for origin in origins:
        parsed = urlparse(origin)
        host = parsed.hostname
        if host and host not in hosts:
            hosts.append(host)
    return hosts


def configure_http_middleware(app, is_production, configured_origins, development_origins):
    """Configure compression and environment-aware credentialed CORS."""
    if is_production:
        trusted_hosts = trusted_hosts_from_origins(configured_origins)
        if trusted_hosts:
            app.add_middleware(
                TrustedHostMiddleware,
                allowed_hosts=trusted_hosts,
            )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=(
            configured_origins
            if is_production
            else (configured_origins or development_origins)
        ),
        allow_origin_regex=(
            None
            if is_production or configured_origins
            else r"^http://(?:localhost|127\.0\.0\.1)(?::\d+)?$"
        ),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Accept", "Content-Type", "X-CSRF-Token"],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1000)


async def apply_security_headers(
    request, call_next, is_production, configured_origins=()
):
    """Apply browser security and private-response cache headers."""
    unsafe_method = request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}
    if unsafe_method:
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                request_bytes = int(content_length)
            except ValueError:
                return JSONResponse(
                    {"detail": "Invalid Content-Length header."},
                    status_code=400,
                )
            if request_bytes < 0:
                return JSONResponse(
                    {"detail": "Invalid Content-Length header."},
                    status_code=400,
                )
            if request_bytes > MAX_REQUEST_BODY_BYTES:
                return JSONResponse(
                    {"detail": "Request body is too large."},
                    status_code=413,
                )
    has_session = bool(request.cookies.get("pathforge_session"))
    if is_production and unsafe_method and has_session:
        request_origin = request.headers.get("origin", "").rstrip("/")
        allowed_origins = {
            str(origin).rstrip("/")
            for origin in configured_origins
            if str(origin).strip()
        }
        if not request_origin or request_origin not in allowed_origins:
            return JSONResponse(
                {"detail": "Request origin could not be verified."},
                status_code=403,
            )

    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    response.headers["Permissions-Policy"] = (
        "camera=(), microphone=(), geolocation=(self), payment=(), usb=()"
    )
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; base-uri 'self'; object-src 'none'; "
        "frame-ancestors 'none'; form-action 'self'; "
        "img-src 'self' data: https:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self' https://ipwho.is"
    )
    private_prefixes = (
        "/account", "/profile", "/applications", "/messages",
        "/notifications", "/dashboard-summary", "/analytics",
        "/saved-jobs", "/saved-searches", "/connected-guidance",
        "/login", "/logout", "/register", "/password-reset",
    )
    if request.url.path.startswith(private_prefixes):
        response.headers["Cache-Control"] = "no-store"
    if is_production and request.url.scheme == "https":
        response.headers["Strict-Transport-Security"] = (
            "max-age=31536000; includeSubDomains"
        )
    return response
