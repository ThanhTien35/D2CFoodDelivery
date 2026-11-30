"""Synchronous AhaMove v3 HTTP client and authentication foundation.

Uses synchronous ``httpx.Client`` with ``trust_env=False``, ``verify=True``,
and ``follow_redirects=False`` to match the synchronous FastAPI + SQLAlchemy
architecture while enforcing strict HTTP transport and error-redaction guardrails.
"""
from __future__ import annotations

import base64
import json
import math
import threading
import time
from typing import Any, Callable, Mapping
from urllib.parse import urlsplit

import httpx

from .config import Settings

AUTH_ENDPOINT_PATH = "/v3/accounts/token"
ESTIMATE_ENDPOINT_PATH = "/v3/orders/estimates"
_DEFAULT_CONSERVATIVE_TTL_SECONDS = 3600.0
_TOKEN_REFRESH_BUFFER_SECONDS = 60.0
_MAX_JWT_EXP_TIMESTAMP = 32503680000.0  # 3000-01-01T00:00:00Z

_SAFE_RETRY_METHODS = frozenset({"GET", "HEAD"})
_ALLOWED_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE"})
_FORBIDDEN_CALLER_HEADERS = frozenset({"authorization", "host"})

_ALLOWED_ERROR_CODES = frozenset({
    "BAD_REQUEST",
    "MISSING_REQUIRED_INFO",
    "INVALID_DATA",
    "NOT_AUTHORIZED",
    "DENY_ACCESS_ORDER_DETAIL",
    "ORDER_NOT_FOUND",
    "PARTNER_NOT_FOUND",
    "NOT_ALLOW_CHANGE_PICKUP_ADDRESS",
    "DUPLICATE_TRACKING_NUMBER",
    "INTERNAL_SERVER_ERROR",
    "SERVICE_UNAVAILABLE",
})

_GENERIC_STATUS_MESSAGES = {
    400: "Bad request",
    401: "Authentication failed",
    403: "Access forbidden",
    404: "Resource not found",
    406: "Not acceptable",
    429: "Rate limit exceeded",
}


class AhaMoveError(Exception):
    """Base exception for all AhaMove client errors."""


class AhaMoveAuthError(AhaMoveError):
    """Raised when authentication fails or credentials/token are rejected."""


class AhaMoveTimeoutError(AhaMoveError):
    """Raised when an HTTP request to AhaMove times out."""


class AhaMoveNetworkError(AhaMoveError):
    """Raised when a network/TLS connection error occurs."""


class AhaMoveInvalidResponseError(AhaMoveError):
    """Raised when AhaMove returns malformed JSON or an unexpected schema."""


class AhaMoveApiError(AhaMoveError):
    """Raised when AhaMove returns a non-success HTTP status code."""

    def __init__(self, status_code: int, message: str) -> None:
        self.status_code = status_code
        super().__init__(f"AhaMove API error HTTP {status_code}: {message}")


def _extract_jwt_exp(token: str) -> float | None:
    """Validate JWT structure and extract numeric ``exp`` solely for refresh scheduling.

    NOTE: This does NOT verify the JWT signature and is never used as proof of
    authentication. Malformed JWT payloads or invalid ``exp`` types (bool, NaN,
    Inf, non-numeric, or out-of-range) raise ``AhaMoveInvalidResponseError``.
    Returns ``None`` only when a well-formed JWT omits ``exp`` (or token is opaque).
    """
    parts = token.split(".")
    if len(parts) != 3:
        if "." in token:
            raise AhaMoveInvalidResponseError("Malformed JWT token structure")
        return None

    payload_b64 = parts[1]
    if not payload_b64:
        raise AhaMoveInvalidResponseError("Malformed JWT token payload")
    padding = "=" * (-len(payload_b64) % 4)
    try:
        decoded = base64.urlsafe_b64decode(payload_b64 + padding)
        data = json.loads(decoded.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise AhaMoveInvalidResponseError("Malformed JWT token payload") from None

    if not isinstance(data, dict):
        raise AhaMoveInvalidResponseError("JWT payload must be a JSON object")

    if "exp" not in data or data["exp"] is None:
        return None

    exp = data["exp"]
    if isinstance(exp, bool) or not isinstance(exp, (int, float)):
        raise AhaMoveInvalidResponseError("JWT 'exp' claim must be numeric")
    exp_float = float(exp)
    if not math.isfinite(exp_float) or exp_float <= 0 or exp_float > _MAX_JWT_EXP_TIMESTAMP:
        raise AhaMoveInvalidResponseError("JWT 'exp' claim is out of valid range")
    return exp_float


def _sanitize_error_message(response: httpx.Response) -> str:
    """Return a strict allowlist-based error summary without raw response text."""
    status = response.status_code
    if status in _GENERIC_STATUS_MESSAGES:
        generic = _GENERIC_STATUS_MESSAGES[status]
    elif 500 <= status < 600:
        generic = "Server error"
    else:
        generic = "Unexpected HTTP error"

    try:
        data = response.json()
        if isinstance(data, dict):
            code = data.get("code")
            if isinstance(code, str) and code.strip() in _ALLOWED_ERROR_CODES:
                return f"{generic} ({code.strip()})"
    except ValueError:
        pass
    return generic


class AhaMoveClient:
    """Thread-safe synchronous HTTP client for AhaMove API v3."""

    def __init__(
        self,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        settings.validate_ahamove_credentials()
        base_url = settings.ahamove_base_url
        if not base_url:
            raise AhaMoveAuthError("AhaMove base URL is not configured")

        parsed_base = urlsplit(base_url)
        if parsed_base.scheme != "https" or not parsed_base.netloc:
            raise AhaMoveAuthError("AhaMove base URL must be a valid HTTPS host")

        self._settings = settings
        self._base_url = base_url
        self._expected_scheme = parsed_base.scheme
        self._expected_netloc = parsed_base.netloc
        self._clock = clock or time.time
        self._lock = threading.Lock()
        self._access_token: str | None = None
        self._token_expires_at: float | None = None

        timeout = httpx.Timeout(
            connect=settings.connect_timeout_seconds,
            read=settings.read_timeout_seconds,
            write=settings.read_timeout_seconds,
            pool=settings.connect_timeout_seconds,
        )
        # trust_env=False prevents system HTTP_PROXY/HTTPS_PROXY/.netrc from intercepting credentials.
        self._client = httpx.Client(
            base_url=self._base_url,
            timeout=timeout,
            verify=True,
            follow_redirects=False,
            trust_env=False,
            transport=transport,
        )

    @property
    def base_url(self) -> str:
        return self._base_url

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> AhaMoveClient:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def __repr__(self) -> str:
        return (
            f"AhaMoveClient(base_url={self._base_url!r}, "
            f"authenticated={self._access_token is not None})"
        )

    def _is_token_valid(self, now: float) -> bool:
        if not self._access_token or self._token_expires_at is None:
            return False
        return now < (self._token_expires_at - _TOKEN_REFRESH_BUFFER_SECONDS)

    def _validate_path(self, path: str) -> str:
        if not isinstance(path, str) or not path:
            raise AhaMoveAuthError("Endpoint path must be a non-empty relative path")
        if any(c in path for c in ("\r", "\n", "\x00", "\\")):
            raise AhaMoveAuthError("Endpoint path contains invalid characters")
        if not path.startswith("/") or path.startswith("//"):
            raise AhaMoveAuthError("Endpoint path must be a relative path starting with '/'")

        parts = urlsplit(path)
        if parts.scheme or parts.netloc:
            raise AhaMoveAuthError("Absolute URLs are not allowed in request path")
        if ".." in parts.path.split("/"):
            raise AhaMoveAuthError("Path traversal segments are not allowed")

        built = self._client.build_request("GET", path)
        if (
            built.url.scheme != self._expected_scheme
            or built.url.netloc.decode("ascii") != self._expected_netloc
        ):
            raise AhaMoveAuthError("Resolved URL does not match configured AhaMove host")
        return path

    def get_access_token(self, force_refresh: bool = False) -> str:
        """Return a cached access token or authenticate with AhaMove ``/v3/accounts/token``."""
        with self._lock:
            now = self._clock()
            if not force_refresh and self._is_token_valid(now):
                assert self._access_token is not None
                return self._access_token

            token, expires_at = self._authenticate(now)
            self._access_token = token
            self._token_expires_at = expires_at
            return token

    def _authenticate(self, now: float) -> tuple[str, float]:
        payload = {
            "mobile": self._settings.ahamove_mobile,
            "api_key": self._settings.ahamove_api_key,
        }
        response = self._send_raw("POST", AUTH_ENDPOINT_PATH, json=payload)

        if response.status_code in (401, 403):
            raise AhaMoveAuthError(
                f"Authentication rejected (HTTP {response.status_code}: {_sanitize_error_message(response)})"
            )
        if response.status_code >= 400:
            raise AhaMoveApiError(
                response.status_code, _sanitize_error_message(response)
            )

        try:
            body = response.json()
        except ValueError:
            raise AhaMoveInvalidResponseError(
                "Authentication response is not valid JSON"
            ) from None

        if not isinstance(body, dict):
            raise AhaMoveInvalidResponseError(
                "Authentication response JSON must be an object"
            )

        token = body.get("token")
        if not isinstance(token, str) or not token.strip():
            raise AhaMoveInvalidResponseError(
                "Authentication response missing valid 'token' field"
            )

        token = token.strip()
        jwt_exp = _extract_jwt_exp(token)
        if jwt_exp is not None:
            if jwt_exp <= now:
                raise AhaMoveAuthError("Authentication returned an expired token")
            expires_at = jwt_exp
        else:
            # Conservative internal cache TTL when token omits 'exp'
            expires_at = now + _DEFAULT_CONSERVATIVE_TTL_SECONDS
        return token, expires_at

    def request(
        self,
        method: str,
        path: str,
        *,
        idempotent: bool = False,
        params: Mapping[str, Any] | None = None,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        """Send an authenticated request to a validated relative AhaMove path.

        Only ``GET`` and ``HEAD`` with ``idempotent=True`` will refresh and retry
        once on HTTP 401. Non-idempotent methods (POST, PUT, PATCH, DELETE) never
        auto-retry.
        """
        method_upper = method.strip().upper()
        if method_upper not in _ALLOWED_METHODS:
            raise AhaMoveAuthError(f"Unsupported HTTP method: {method_upper}")

        validated_path = self._validate_path(path)

        req_headers: dict[str, str] = {}
        if headers is not None:
            for k, v in headers.items():
                if k.strip().lower() in _FORBIDDEN_CALLER_HEADERS:
                    raise AhaMoveAuthError(
                        f"Caller is not allowed to override security header {k!r}"
                    )
                req_headers[k] = v

        token = self.get_access_token()
        req_headers["Authorization"] = f"Bearer {token}"

        can_retry = idempotent and method_upper in _SAFE_RETRY_METHODS
        response = self._send_raw(
            method_upper,
            validated_path,
            params=params,
            json=json,
            headers=req_headers,
        )
        if response.status_code == 401 and can_retry:
            refreshed = self.get_access_token(force_refresh=True)
            req_headers["Authorization"] = f"Bearer {refreshed}"
            response = self._send_raw(
                method_upper,
                validated_path,
                params=params,
                json=json,
                headers=req_headers,
            )

        if response.status_code == 401:
            raise AhaMoveAuthError(
                f"Unauthorized (HTTP 401: {_sanitize_error_message(response)})"
            )
        if response.status_code >= 400:
            raise AhaMoveApiError(
                response.status_code, _sanitize_error_message(response)
            )
        return response

    def estimate_order(self, payload: Mapping[str, Any]) -> Any:
        """Call AhaMove ``POST /v3/orders/estimates`` using guarded ``request()``."""
        response = self.request(
            "POST",
            ESTIMATE_ENDPOINT_PATH,
            idempotent=False,
            json=dict(payload),
        )
        try:
            return response.json()
        except ValueError:
            raise AhaMoveInvalidResponseError(
                "Estimate response is not valid JSON"
            ) from None

    def _send_raw(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, Any] | None = None,
        json: Any = None,
        headers: Mapping[str, str] | None = None,
    ) -> httpx.Response:
        try:
            response = self._client.request(
                method,
                path,
                params=params,
                json=json,
                headers=headers,
            )
        except httpx.TimeoutException:
            raise AhaMoveTimeoutError(f"Request to {path} timed out") from None
        except httpx.RequestError as exc:
            raise AhaMoveNetworkError(
                f"Network error calling {path}: {exc.__class__.__name__}"
            ) from None

        if 300 <= response.status_code < 400:
            raise AhaMoveApiError(
                response.status_code, "Unexpected redirect response blocked"
            )
        return response
