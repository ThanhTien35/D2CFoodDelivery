"""Firebase Admin SDK notification adapter (lazy-initialized, no secret logging, safe error classification)."""
from __future__ import annotations

import logging
from typing import Any

from .config import NotificationSettings
from .notification_adapter import (
    NotificationMessagePayload,
    NotificationSendOutcome,
    NotificationSendResult,
)

logger = logging.getLogger(__name__)


class FirebaseNotificationAdapter:
    """Sends data-first FCM messages via official firebase_admin.messaging.send()."""

    def __init__(
        self,
        settings: NotificationSettings,
        *,
        app_name: str = "d2c_food_notifications",
        http_timeout_seconds: float = 10.0,
        sdk_module: Any = None,
    ) -> None:
        settings.validate_firebase_configuration()
        self._settings = settings
        self._app_name = app_name
        self._http_timeout_seconds = http_timeout_seconds
        self._sdk = sdk_module
        self._app: Any = None

    def _ensure_app(self) -> tuple[Any, Any, Any]:
        if self._sdk is not None:
            firebase_admin, messaging, exceptions = self._sdk
        else:
            import firebase_admin
            from firebase_admin import exceptions, messaging

        if self._app is not None:
            return self._app, messaging, exceptions

        try:
            self._app = firebase_admin.get_app(self._app_name)
        except ValueError:
            options: dict[str, Any] = {
                "projectId": self._settings.firebase_project_id,
                "httpTimeout": self._http_timeout_seconds,
            }
            self._app = firebase_admin.initialize_app(options=options, name=self._app_name)
        return self._app, messaging, exceptions

    def send(self, token: str, payload: NotificationMessagePayload) -> NotificationSendResult:
        app, messaging, exceptions = self._ensure_app()
        # Data-only message with high-priority AndroidConfig so P08-B can validate session before displaying.
        msg = messaging.Message(
            data={str(k): str(v) for k, v in payload.data.items()},
            android=messaging.AndroidConfig(priority="high"),
            token=token,
        )
        try:
            msg_id = messaging.send(msg, dry_run=False, app=app)
            return NotificationSendResult(
                outcome=NotificationSendOutcome.ACCEPTED,
                provider_message_id=str(msg_id),
            )
        except messaging.UnregisteredError:
            return NotificationSendResult(
                outcome=NotificationSendOutcome.INVALID_TOKEN,
                error_code="FCM_UNREGISTERED",
                deactivate_token=True,
                retryable=False,
            )
        except messaging.SenderIdMismatchError:
            return NotificationSendResult(
                outcome=NotificationSendOutcome.INVALID_TOKEN,
                error_code="FCM_SENDER_ID_MISMATCH",
                deactivate_token=True,
                retryable=False,
            )
        except messaging.QuotaExceededError:
            return NotificationSendResult(
                outcome=NotificationSendOutcome.RATE_LIMITED,
                error_code="FCM_QUOTA_EXCEEDED",
                deactivate_token=False,
                retryable=True,
            )
        except messaging.ThirdPartyAuthError:
            return NotificationSendResult(
                outcome=NotificationSendOutcome.AUTH_CONFIG_ERROR,
                error_code="FCM_THIRD_PARTY_AUTH_ERROR",
                deactivate_token=False,
                retryable=False,
            )
        except exceptions.InvalidArgumentError:
            # Do NOT deactivate token on generic INVALID_ARGUMENT (may be malformed payload)
            return NotificationSendResult(
                outcome=NotificationSendOutcome.PERMANENT_PAYLOAD_ERROR,
                error_code="FCM_INVALID_ARGUMENT",
                deactivate_token=False,
                retryable=False,
            )
        except (exceptions.UnauthenticatedError, exceptions.PermissionDeniedError):
            return NotificationSendResult(
                outcome=NotificationSendOutcome.AUTH_CONFIG_ERROR,
                error_code="FCM_AUTH_ERROR",
                deactivate_token=False,
                retryable=False,
            )
        except (exceptions.UnavailableError, exceptions.DeadlineExceededError, exceptions.InternalError):
            return NotificationSendResult(
                outcome=NotificationSendOutcome.RETRYABLE_ERROR,
                error_code="FCM_TRANSIENT_ERROR",
                deactivate_token=False,
                retryable=True,
            )
        except exceptions.FirebaseError as exc:
            logger.warning("FCM send failed with FirebaseError (%s)", type(exc).__name__)
            return NotificationSendResult(
                outcome=NotificationSendOutcome.UNKNOWN_ERROR,
                error_code="FCM_FIREBASE_ERROR",
                deactivate_token=False,
                retryable=True,
            )
