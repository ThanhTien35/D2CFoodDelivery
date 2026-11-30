"""Unit tests for NotificationConfig, Disabled/Mock adapters, and FirebaseNotificationAdapter."""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from firebase_admin import exceptions, messaging

from app.config import NotificationConfigError, NotificationProviderMode, NotificationSettings, load_notification_settings
from app.firebase_notification_adapter import FirebaseNotificationAdapter
from app.notification_adapter import (
    DisabledNotificationAdapter,
    MockDemoNotificationAdapter,
    NotificationMessagePayload,
    NotificationSendOutcome,
)
from app.notification_service import build_notification_adapter


def _sample_payload() -> NotificationMessagePayload:
    return NotificationMessagePayload(
        notification_id="notif-uuid-1",
        event_id="order:1:accepted",
        event_type="ORDER_ACCEPTED",
        title="Quán đã nhận đơn",
        body="Đơn hàng của bạn đang được chuẩn bị.",
        channel_id="d2c_order_updates",
        data={"schema_version": "1", "notification_id": "notif-uuid-1", "order_id": "1"},
    )


def test_default_notification_mode_is_disabled_and_never_reports_sent():
    cfg = load_notification_settings(env={})
    assert cfg.mode == NotificationProviderMode.DISABLED
    adapter = build_notification_adapter(cfg)
    assert isinstance(adapter, DisabledNotificationAdapter)
    res = adapter.send("tok-synthetic-1", _sample_payload())
    assert res.outcome == NotificationSendOutcome.DISABLED
    assert res.outcome != NotificationSendOutcome.ACCEPTED


def test_mock_demo_mode_marks_simulated():
    cfg = load_notification_settings(env={"NOTIFICATION_PROVIDER_MODE": "MOCK_DEMO"})
    adapter = build_notification_adapter(cfg)
    assert isinstance(adapter, MockDemoNotificationAdapter)
    res = adapter.send("tok-synthetic-1", _sample_payload())
    assert res.outcome == NotificationSendOutcome.SIMULATED
    assert res.provider_message_id.startswith("mock-demo-")


def test_firebase_mode_missing_config_fails_explicitly_without_mock_fallback(monkeypatch):
    monkeypatch.delenv("GOOGLE_APPLICATION_CREDENTIALS", raising=False)
    cfg = NotificationSettings(mode=NotificationProviderMode.FIREBASE, firebase_project_id=None)
    with pytest.raises(NotificationConfigError):
        build_notification_adapter(cfg)

    cfg2 = NotificationSettings(mode=NotificationProviderMode.FIREBASE, firebase_project_id="proj-1")
    with pytest.raises(NotificationConfigError):
        build_notification_adapter(cfg2)


def test_firebase_adapter_outcomes_with_fake_sdk(tmp_path, monkeypatch):
    cred_file = tmp_path / "fake_sa.json"
    cred_file.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("GOOGLE_APPLICATION_CREDENTIALS", str(cred_file))
    cfg = NotificationSettings(mode=NotificationProviderMode.FIREBASE, firebase_project_id="d2c-test-proj")

    sent_msgs = []
    outcome_box = {"exc": None, "ret": "projects/d2c-test-proj/messages/m-1"}

    class FakeMessaging:
        UnregisteredError = messaging.UnregisteredError
        SenderIdMismatchError = messaging.SenderIdMismatchError
        QuotaExceededError = messaging.QuotaExceededError
        ThirdPartyAuthError = messaging.ThirdPartyAuthError
        Message = messaging.Message
        AndroidConfig = messaging.AndroidConfig

        @staticmethod
        def send(msg, dry_run=False, app=None):
            sent_msgs.append((msg, dry_run, app))
            if outcome_box["exc"] is not None:
                raise outcome_box["exc"]
            return outcome_box["ret"]

    class FakeFirebaseAdmin:
        @staticmethod
        def get_app(name):
            raise ValueError("not init")

        @staticmethod
        def initialize_app(options=None, name=None):
            return SimpleNamespace(name=name, options=options)

    adapter = FirebaseNotificationAdapter(cfg, sdk_module=(FakeFirebaseAdmin, FakeMessaging, exceptions))

    # 1. Success
    r_ok = adapter.send("tok-synthetic-abc123", _sample_payload())
    assert r_ok.outcome == NotificationSendOutcome.ACCEPTED
    assert r_ok.provider_message_id == "projects/d2c-test-proj/messages/m-1"
    assert sent_msgs[0][1] is False

    # 2. UnregisteredError -> deactivate_token=True
    outcome_box["exc"] = messaging.UnregisteredError("unregistered")
    r_unreg = adapter.send("tok-synthetic-abc123", _sample_payload())
    assert r_unreg.outcome == NotificationSendOutcome.INVALID_TOKEN
    assert r_unreg.deactivate_token is True
    assert r_unreg.retryable is False

    # 3. SenderIdMismatchError -> deactivate_token=True
    outcome_box["exc"] = messaging.SenderIdMismatchError("mismatch")
    r_sid = adapter.send("tok-synthetic-abc123", _sample_payload())
    assert r_sid.outcome == NotificationSendOutcome.INVALID_TOKEN
    assert r_sid.deactivate_token is True

    # 4. InvalidArgumentError -> permanent payload error, MUST NOT deactivate token (D07)
    outcome_box["exc"] = exceptions.InvalidArgumentError("bad payload")
    r_inv = adapter.send("tok-synthetic-abc123", _sample_payload())
    assert r_inv.outcome == NotificationSendOutcome.PERMANENT_PAYLOAD_ERROR
    assert r_inv.deactivate_token is False
    assert r_inv.retryable is False

    # 5. QuotaExceededError / UnavailableError -> retryable
    outcome_box["exc"] = messaging.QuotaExceededError("quota")
    r_quota = adapter.send("tok-synthetic-abc123", _sample_payload())
    assert r_quota.outcome == NotificationSendOutcome.RATE_LIMITED
    assert r_quota.retryable is True

    outcome_box["exc"] = exceptions.UnavailableError("unavailable")
    r_unavail = adapter.send("tok-synthetic-abc123", _sample_payload())
    assert r_unavail.outcome == NotificationSendOutcome.RETRYABLE_ERROR
    assert r_unavail.retryable is True

    # 6. ThirdPartyAuthError -> auth config error, non-retryable
    outcome_box["exc"] = messaging.ThirdPartyAuthError("bad auth")
    r_auth = adapter.send("tok-synthetic-abc123", _sample_payload())
    assert r_auth.outcome == NotificationSendOutcome.AUTH_CONFIG_ERROR
    assert r_auth.retryable is False
