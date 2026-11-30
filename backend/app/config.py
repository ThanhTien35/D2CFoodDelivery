"""Environment configuration and validation for delivery provider integration.

Importing this module has no side effects: it does not read files, call APIs,
or access the database until ``load_settings()`` is explicitly invoked.
"""
from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Mapping


class AhaMoveConfigError(ValueError):
    """Raised when delivery provider or AhaMove configuration is missing or invalid."""


class ProviderMode(str, Enum):
    MOCK_TEST = "MOCK_TEST"
    MOCK_DEMO = "MOCK_DEMO"
    AHAMOVE_STAGING = "AHAMOVE_STAGING"
    AHAMOVE_PRODUCTION = "AHAMOVE_PRODUCTION"


AHAMOVE_STAGING_HOST = "https://partner-apistg.ahamove.com"
AHAMOVE_PRODUCTION_HOST = "https://partner-api.ahamove.com"

_MOBILE_RE = re.compile(r"^(0[0-9]{9}|84[0-9]{9})$")
_SERVICE_GROUP_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]*$")
_ALLOWED_WEBHOOK_AUTH_MODES = frozenset({"BEARER_TOKEN", "API_KEY"})
_DEFAULT_CONNECT_TIMEOUT = 5.0
_DEFAULT_READ_TIMEOUT = 15.0
_MAX_TIMEOUT_SECONDS = 120.0
_DEFAULT_POLLING_INTERVAL = 30.0
_DEFAULT_POLLING_BATCH_SIZE = 5
_DEFAULT_SYNC_MIN_INTERVAL = 30.0
_DEFAULT_SYNC_BACKOFF_MAX = 300.0


def _parse_env_file(path: Path) -> dict[str, str]:
    """Minimal stdlib-only .env parser (no side effects, ignores comments/blank lines)."""
    parsed: dict[str, str] = {}
    if not path.is_file():
        return parsed
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        if key:
            parsed[key] = value
    return parsed


def _parse_bool(raw: str | None, default: bool, field_name: str) -> bool:
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in ("true", "1", "yes"):
        return True
    if normalized in ("false", "0", "no"):
        return False
    raise AhaMoveConfigError(
        f"{field_name} must be a valid boolean ('true' or 'false')"
    )


def _parse_timeout(raw: str | None, default: float, field_name: str) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise AhaMoveConfigError(f"{field_name} must be a valid number") from exc
    if not math.isfinite(value) or value <= 0 or value > _MAX_TIMEOUT_SECONDS:
        raise AhaMoveConfigError(
            f"{field_name} must be > 0 and <= {_MAX_TIMEOUT_SECONDS}"
        )
    return value


def _parse_coord(
    raw: str | None, min_val: float, max_val: float, field_name: str
) -> float | None:
    if raw is None or not raw.strip():
        return None
    try:
        value = float(raw.strip())
    except ValueError as exc:
        raise AhaMoveConfigError(f"{field_name} must be a valid number") from exc
    if not math.isfinite(value) or value < min_val or value > max_val:
        raise AhaMoveConfigError(
            f"{field_name} must be between {min_val} and {max_val}"
        )
    return value


@dataclass(frozen=True)
class Settings:
    provider_mode: ProviderMode
    allow_production: bool = False
    ahamove_api_key: str | None = None
    ahamove_mobile: str | None = None
    connect_timeout_seconds: float = _DEFAULT_CONNECT_TIMEOUT
    read_timeout_seconds: float = _DEFAULT_READ_TIMEOUT
    ahamove_service_group: str | None = None
    store_pickup_name: str | None = None
    store_pickup_phone: str | None = None
    store_pickup_address: str | None = None
    store_pickup_lat: float | None = None
    store_pickup_lng: float | None = None
    webhook_enabled: bool = False
    webhook_auth_mode: str = "BEARER_TOKEN"
    webhook_secret: str | None = None
    polling_enabled: bool = False
    polling_interval_seconds: float = _DEFAULT_POLLING_INTERVAL
    polling_batch_size: int = _DEFAULT_POLLING_BATCH_SIZE
    sync_min_interval_seconds: float = _DEFAULT_SYNC_MIN_INTERVAL
    sync_backoff_max_seconds: float = _DEFAULT_SYNC_BACKOFF_MAX

    @property
    def ahamove_base_url(self) -> str | None:
        """Return verified AhaMove host URL (host only, without /v3) for AhaMove modes."""
        if self.provider_mode == ProviderMode.AHAMOVE_STAGING:
            return AHAMOVE_STAGING_HOST
        if self.provider_mode == ProviderMode.AHAMOVE_PRODUCTION:
            return AHAMOVE_PRODUCTION_HOST
        return None

    def validate_ahamove_credentials(self) -> None:
        """Validate that AhaMove mode, safety guards, and credentials are valid."""
        if self.provider_mode not in (
            ProviderMode.AHAMOVE_STAGING,
            ProviderMode.AHAMOVE_PRODUCTION,
        ):
            raise AhaMoveConfigError(
                f"AhaMoveClient requires AHAMOVE_STAGING or AHAMOVE_PRODUCTION mode, "
                f"got {self.provider_mode.value}"
            )
        if (
            self.provider_mode == ProviderMode.AHAMOVE_PRODUCTION
            and not self.allow_production
        ):
            raise AhaMoveConfigError(
                "AHAMOVE_PRODUCTION is disabled unless AHAMOVE_ALLOW_PRODUCTION=true"
            )
        if not self.ahamove_api_key or not self.ahamove_api_key.strip():
            raise AhaMoveConfigError("AHAMOVE_API_KEY is required for AhaMove mode")
        if not self.ahamove_mobile or not _MOBILE_RE.match(self.ahamove_mobile.strip()):
            raise AhaMoveConfigError(
                "AHAMOVE_MOBILE must be a valid Vietnam phone number (0xxxxxxxxx or 84xxxxxxxxx)"
            )

    def validate_webhook_config(self) -> None:
        """Fail-closed validation for AhaMove Staging webhook authentication."""
        if not self.webhook_enabled:
            raise AhaMoveConfigError("AhaMove webhook is disabled")
        if self.provider_mode != ProviderMode.AHAMOVE_STAGING:
            raise AhaMoveConfigError("AhaMove webhook is only supported in AHAMOVE_STAGING mode")
        if self.webhook_auth_mode not in _ALLOWED_WEBHOOK_AUTH_MODES:
            raise AhaMoveConfigError(f"Unsupported webhook auth mode: {self.webhook_auth_mode!r}")
        if not self.webhook_secret or not self.webhook_secret.strip():
            raise AhaMoveConfigError("AHAMOVE_WEBHOOK_SECRET is required when webhook is enabled")
        if self.ahamove_api_key and self.webhook_secret.strip() == self.ahamove_api_key.strip():
            raise AhaMoveConfigError("AHAMOVE_WEBHOOK_SECRET must not reuse AHAMOVE_API_KEY")

    def __repr__(self) -> str:
        masked_key = "***" if self.ahamove_api_key else None
        masked_mobile = "***" if self.ahamove_mobile else None
        masked_wh = "***" if self.webhook_secret else None
        return (
            f"Settings(provider_mode={self.provider_mode.value!r}, "
            f"allow_production={self.allow_production}, "
            f"ahamove_api_key={masked_key!r}, ahamove_mobile={masked_mobile!r}, "
            f"webhook_enabled={self.webhook_enabled}, webhook_secret={masked_wh!r}, "
            f"polling_enabled={self.polling_enabled}, "
            f"connect_timeout_seconds={self.connect_timeout_seconds}, "
            f"read_timeout_seconds={self.read_timeout_seconds})"
        )


def load_settings(
    env: Mapping[str, str] | None = None,
    env_file: Path | None = None,
) -> Settings:
    """Load and validate configuration from ``env`` (or ``os.environ`` + optional ``env_file``)."""
    merged: dict[str, str] = {}
    if env is not None:
        merged.update(env)
    else:
        if env_file is not None:
            merged.update(_parse_env_file(env_file))
        merged.update(os.environ)

    raw_mode = (merged.get("DELIVERY_PROVIDER_MODE") or "").strip()
    if not raw_mode:
        raise AhaMoveConfigError(
            "DELIVERY_PROVIDER_MODE is required (MOCK_TEST, MOCK_DEMO, AHAMOVE_STAGING, or AHAMOVE_PRODUCTION)"
        )
    try:
        mode = ProviderMode(raw_mode)
    except ValueError as exc:
        raise AhaMoveConfigError(f"Invalid DELIVERY_PROVIDER_MODE: {raw_mode!r}") from exc

    allow_production = _parse_bool(
        merged.get("AHAMOVE_ALLOW_PRODUCTION"),
        False,
        "AHAMOVE_ALLOW_PRODUCTION",
    )
    connect_timeout = _parse_timeout(
        merged.get("AHAMOVE_CONNECT_TIMEOUT_SECONDS"),
        _DEFAULT_CONNECT_TIMEOUT,
        "AHAMOVE_CONNECT_TIMEOUT_SECONDS",
    )
    read_timeout = _parse_timeout(
        merged.get("AHAMOVE_READ_TIMEOUT_SECONDS"),
        _DEFAULT_READ_TIMEOUT,
        "AHAMOVE_READ_TIMEOUT_SECONDS",
    )

    lat = _parse_coord(merged.get("STORE_PICKUP_LAT"), -90.0, 90.0, "STORE_PICKUP_LAT")
    lng = _parse_coord(merged.get("STORE_PICKUP_LNG"), -180.0, 180.0, "STORE_PICKUP_LNG")

    def _clean(key: str) -> str | None:
        val = merged.get(key)
        return val.strip() if val and val.strip() else None

    raw_service_group = _clean("AHAMOVE_SERVICE_GROUP")
    service_group: str | None = None
    if raw_service_group is not None:
        normalized_sg = raw_service_group.upper()
        if not _SERVICE_GROUP_RE.match(normalized_sg):
            raise AhaMoveConfigError("AHAMOVE_SERVICE_GROUP contains invalid characters")
        service_group = normalized_sg

    webhook_enabled = _parse_bool(merged.get("AHAMOVE_WEBHOOK_ENABLED"), False, "AHAMOVE_WEBHOOK_ENABLED")
    webhook_auth_mode = (_clean("AHAMOVE_WEBHOOK_AUTH_MODE") or "BEARER_TOKEN").upper()
    if webhook_auth_mode not in _ALLOWED_WEBHOOK_AUTH_MODES:
        raise AhaMoveConfigError("AHAMOVE_WEBHOOK_AUTH_MODE must be BEARER_TOKEN or API_KEY")
    webhook_secret = _clean("AHAMOVE_WEBHOOK_SECRET")

    polling_enabled = _parse_bool(merged.get("AHAMOVE_POLLING_ENABLED"), False, "AHAMOVE_POLLING_ENABLED")
    polling_interval = _parse_timeout(
        merged.get("AHAMOVE_POLLING_INTERVAL_SECONDS"),
        _DEFAULT_POLLING_INTERVAL,
        "AHAMOVE_POLLING_INTERVAL_SECONDS",
    )
    if polling_interval < 5.0 or polling_interval > 3600.0:
        raise AhaMoveConfigError("AHAMOVE_POLLING_INTERVAL_SECONDS must be between 5 and 3600")

    raw_batch = _clean("AHAMOVE_POLLING_BATCH_SIZE")
    if raw_batch is None:
        polling_batch_size = _DEFAULT_POLLING_BATCH_SIZE
    else:
        try:
            polling_batch_size = int(raw_batch)
        except ValueError as exc:
            raise AhaMoveConfigError("AHAMOVE_POLLING_BATCH_SIZE must be an integer") from exc
        if polling_batch_size < 1 or polling_batch_size > 20:
            raise AhaMoveConfigError("AHAMOVE_POLLING_BATCH_SIZE must be between 1 and 20")

    sync_min_interval = _parse_timeout(
        merged.get("AHAMOVE_SYNC_MIN_INTERVAL_SECONDS"),
        _DEFAULT_SYNC_MIN_INTERVAL,
        "AHAMOVE_SYNC_MIN_INTERVAL_SECONDS",
    )
    if sync_min_interval < 5.0 or sync_min_interval > 3600.0:
        raise AhaMoveConfigError("AHAMOVE_SYNC_MIN_INTERVAL_SECONDS must be between 5 and 3600")

    sync_backoff_max = _parse_timeout(
        merged.get("AHAMOVE_SYNC_BACKOFF_MAX_SECONDS"),
        _DEFAULT_SYNC_BACKOFF_MAX,
        "AHAMOVE_SYNC_BACKOFF_MAX_SECONDS",
    )
    if sync_backoff_max < 10.0 or sync_backoff_max > 3600.0:
        raise AhaMoveConfigError("AHAMOVE_SYNC_BACKOFF_MAX_SECONDS must be between 10 and 3600")

    return Settings(
        provider_mode=mode,
        allow_production=allow_production,
        ahamove_api_key=_clean("AHAMOVE_API_KEY"),
        ahamove_mobile=_clean("AHAMOVE_MOBILE"),
        connect_timeout_seconds=connect_timeout,
        read_timeout_seconds=read_timeout,
        ahamove_service_group=service_group,
        store_pickup_name=_clean("STORE_PICKUP_NAME"),
        store_pickup_phone=_clean("STORE_PICKUP_PHONE"),
        store_pickup_address=_clean("STORE_PICKUP_ADDRESS"),
        store_pickup_lat=lat,
        store_pickup_lng=lng,
        webhook_enabled=webhook_enabled,
        webhook_auth_mode=webhook_auth_mode,
        webhook_secret=webhook_secret,
        polling_enabled=polling_enabled,
        polling_interval_seconds=polling_interval,
        polling_batch_size=polling_batch_size,
        sync_min_interval_seconds=sync_min_interval,
        sync_backoff_max_seconds=sync_backoff_max,
    )


class NotificationProviderMode(str, Enum):
    DISABLED = "DISABLED"
    MOCK_TEST = "MOCK_TEST"
    MOCK_DEMO = "MOCK_DEMO"
    FIREBASE = "FIREBASE"


class NotificationConfigError(ValueError):
    """Raised when notification configuration is missing or invalid."""


@dataclass(frozen=True)
class NotificationSettings:
    mode: NotificationProviderMode = NotificationProviderMode.DISABLED
    firebase_project_id: str | None = None
    demo_registration_enabled: bool = False
    polling_enabled: bool = False
    polling_interval_seconds: float = 10.0
    batch_size: int = 10
    max_attempts: int = 5
    retry_base_seconds: float = 15.0
    retry_max_seconds: float = 300.0
    processing_lease_seconds: float = 60.0

    def validate_firebase_configuration(self) -> None:
        if self.mode != NotificationProviderMode.FIREBASE:
            return
        if not self.firebase_project_id or not self.firebase_project_id.strip():
            raise NotificationConfigError("FIREBASE_PROJECT_ID is required when NOTIFICATION_PROVIDER_MODE=FIREBASE")
        cred_path = (os.environ.get("GOOGLE_APPLICATION_CREDENTIALS") or "").strip()
        if not cred_path or not Path(cred_path).is_file():
            raise NotificationConfigError(
                "GOOGLE_APPLICATION_CREDENTIALS must point to an existing service account JSON file in FIREBASE mode"
            )


def load_notification_settings(
    env: Mapping[str, str] | None = None,
    env_file: Path | None = None,
) -> NotificationSettings:
    """Load notification configuration with DISABLED as safe default (no implicit Firebase init)."""
    merged: dict[str, str] = {}
    if env is not None:
        merged.update(env)
    else:
        if env_file is not None:
            merged.update(_parse_env_file(env_file))
        merged.update(os.environ)

    raw_mode = (merged.get("NOTIFICATION_PROVIDER_MODE") or "DISABLED").strip().upper()
    try:
        mode = NotificationProviderMode(raw_mode)
    except ValueError as exc:
        raise NotificationConfigError(f"Invalid NOTIFICATION_PROVIDER_MODE: {raw_mode!r}") from exc

    def _bool(name: str, default: bool = False) -> bool:
        val = (merged.get(name) or "").strip().lower()
        if not val:
            return default
        return val in ("1", "true", "yes", "on")

    def _float(name: str, default: float, lo: float, hi: float) -> float:
        raw = (merged.get(name) or "").strip()
        if not raw:
            return default
        try:
            v = float(raw)
        except ValueError as exc:
            raise NotificationConfigError(f"{name} must be a number") from exc
        if not math.isfinite(v) or v < lo or v > hi:
            raise NotificationConfigError(f"{name} must be between {lo} and {hi}")
        return v

    def _int(name: str, default: int, lo: int, hi: int) -> int:
        raw = (merged.get(name) or "").strip()
        if not raw:
            return default
        try:
            v = int(raw)
        except ValueError as exc:
            raise NotificationConfigError(f"{name} must be an integer") from exc
        if v < lo or v > hi:
            raise NotificationConfigError(f"{name} must be between {lo} and {hi}")
        return v

    project_id = (merged.get("FIREBASE_PROJECT_ID") or "").strip() or None
    return NotificationSettings(
        mode=mode,
        firebase_project_id=project_id,
        demo_registration_enabled=_bool("NOTIFICATION_DEMO_REGISTRATION_ENABLED", False),
        polling_enabled=_bool("NOTIFICATION_POLLING_ENABLED", False),
        polling_interval_seconds=_float("NOTIFICATION_POLL_INTERVAL_SECONDS", 10.0, 1.0, 3600.0),
        batch_size=_int("NOTIFICATION_BATCH_SIZE", 10, 1, 100),
        max_attempts=_int("NOTIFICATION_MAX_ATTEMPTS", 5, 1, 20),
        retry_base_seconds=_float("NOTIFICATION_RETRY_BASE_SECONDS", 15.0, 1.0, 3600.0),
        retry_max_seconds=_float("NOTIFICATION_RETRY_MAX_SECONDS", 300.0, 5.0, 86400.0),
        processing_lease_seconds=_float("NOTIFICATION_PROCESSING_LEASE_SECONDS", 60.0, 5.0, 3600.0),
    )
