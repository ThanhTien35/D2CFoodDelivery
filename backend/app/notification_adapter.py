"""Notification provider adapter interface and deterministic local mock/disabled adapters."""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class NotificationSendOutcome(str, Enum):
    ACCEPTED = "ACCEPTED"
    SIMULATED = "SIMULATED"
    DISABLED = "DISABLED"
    INVALID_TOKEN = "INVALID_TOKEN"
    RETRYABLE_ERROR = "RETRYABLE_ERROR"
    RATE_LIMITED = "RATE_LIMITED"
    PERMANENT_PAYLOAD_ERROR = "PERMANENT_PAYLOAD_ERROR"
    AUTH_CONFIG_ERROR = "AUTH_CONFIG_ERROR"
    UNKNOWN_ERROR = "UNKNOWN_ERROR"


@dataclass(frozen=True)
class NotificationMessagePayload:
    notification_id: str
    event_id: str
    event_type: str
    title: str
    body: str
    channel_id: str
    data: dict[str, str]


@dataclass(frozen=True)
class NotificationSendResult:
    outcome: NotificationSendOutcome
    provider_message_id: str | None = None
    error_code: str | None = None
    deactivate_token: bool = False
    retryable: bool = False


class NotificationAdapter(Protocol):
    def send(self, token: str, payload: NotificationMessagePayload) -> NotificationSendResult:
        ...


class DisabledNotificationAdapter:
    """Explicit disabled mode: performs zero sends and never reports SENT."""

    def send(self, token: str, payload: NotificationMessagePayload) -> NotificationSendResult:
        return NotificationSendResult(
            outcome=NotificationSendOutcome.DISABLED,
            error_code="NOTIFICATION_DISABLED",
            deactivate_token=False,
            retryable=False,
        )


class MockDemoNotificationAdapter:
    """Explicit simulated demo mode: clearly marked SIMULATED, never SENT."""

    def send(self, token: str, payload: NotificationMessagePayload) -> NotificationSendResult:
        return NotificationSendResult(
            outcome=NotificationSendOutcome.SIMULATED,
            provider_message_id=f"mock-demo-{payload.notification_id[:16]}",
            deactivate_token=False,
            retryable=False,
        )


class MockTestNotificationAdapter:
    """Deterministic in-memory adapter for unit/integration tests."""

    def __init__(self, handler=None) -> None:
        self._handler = handler
        self.sent_calls: list[tuple[str, NotificationMessagePayload]] = []

    def send(self, token: str, payload: NotificationMessagePayload) -> NotificationSendResult:
        self.sent_calls.append((token, payload))
        if self._handler is not None:
            return self._handler(token, payload)
        return NotificationSendResult(
            outcome=NotificationSendOutcome.ACCEPTED,
            provider_message_id=f"mock-test-{len(self.sent_calls)}",
        )
