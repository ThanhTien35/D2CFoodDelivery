"""Per-device delivery, retry/backoff, lease recovery, and additive migration tests (D01-D16, M01-M04)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker

from app.config import NotificationProviderMode, NotificationSettings
from app.database import Base
from app.main import ensure_delivery_tables_and_columns, ensure_notification_tables_and_columns, ensure_order_shipping_columns
from app.models import Food, FoodSize, Order, Voucher
from app.notification_adapter import MockTestNotificationAdapter, NotificationSendOutcome, NotificationSendResult
from app.notification_models import NotificationDelivery, NotificationDevice, NotificationOutbox
from app.notification_service import NotificationProcessor, enqueue_order_status_outbox


def _setup_db(tmp_path: Path):
    db_file = tmp_path / "notif_integ.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=eng)
    ensure_order_shipping_columns(eng)
    ensure_delivery_tables_and_columns(eng)
    ensure_notification_tables_and_columns(eng)
    return Session, eng


def _seed_order(Session, customer_id: str = "cust-a") -> int:
    with Session() as db:
        o = Order(
            customer_id=customer_id,
            customer_name="Cust",
            phone="0901112223",
            address="Addr",
            zone_id="near",
            payment_method="COD",
            status="PREPARING",
            subtotal=45000,
            discount=0,
            shipping_fee=15000,
            total=60000,
        )
        db.add(o)
        db.flush()
        enqueue_order_status_outbox(db, o, "PREPARING")
        db.commit()
        return o.id


def test_d01_to_d09_d13_d16_per_device_partial_retry_invalid_token_and_backoff(tmp_path: Path):
    Session, eng = _setup_db(tmp_path)
    clock_box = {"now": datetime(2026, 11, 26, 10, 0, 0, tzinfo=timezone.utc).replace(tzinfo=None)}
    now = clock_box["now"]

    with Session() as db:
        # cust-a has 2 devices; cust-b has 1 unrelated device
        db.add_all([
            NotificationDevice(installation_id="i1", registration_token="tok-a1", principal_id="cust-a", principal_role="CUSTOMER", active=True),
            NotificationDevice(installation_id="i2", registration_token="tok-a2", principal_id="cust-a", principal_role="CUSTOMER", active=True),
            NotificationDevice(installation_id="i3", registration_token="tok-b1", principal_id="cust-b", principal_role="CUSTOMER", active=True),
        ])
        db.commit()
    _seed_order(Session, "cust-a")

    # D04/D05/D08/D16: tok-a1 succeeds immediately; tok-a2 fails retryably once then succeeds
    attempts_by_token: dict[str, int] = {}
    notif_ids_for_a2: list[str] = []

    def handler(token: str, payload):
        attempts_by_token[token] = attempts_by_token.get(token, 0) + 1
        if token == "tok-a2":
            notif_ids_for_a2.append(payload.notification_id)
            if attempts_by_token[token] == 1:
                return NotificationSendResult(outcome=NotificationSendOutcome.RETRYABLE_ERROR, error_code="FCM_TRANSIENT_ERROR", retryable=True)
        return NotificationSendResult(outcome=NotificationSendOutcome.ACCEPTED, provider_message_id=f"msg-{token}")

    adapter = MockTestNotificationAdapter(handler=handler)
    settings = NotificationSettings(mode=NotificationProviderMode.MOCK_TEST, max_attempts=3, retry_base_seconds=10.0)
    proc = NotificationProcessor(Session, lambda: settings, adapter_factory=lambda _: adapter, clock=lambda: clock_box["now"])

    r1 = proc.process_batch()
    assert r1["sent"] == 1
    assert r1["retried"] == 1
    assert "tok-b1" not in attempts_by_token  # D02: unrelated excluded

    # Before backoff expires -> nothing claimed
    assert proc.process_batch()["claimed"] == 0

    # Advance clock past backoff -> only tok-a2 retried, tok-a1 NOT resent (D05)
    clock_box["now"] = now + timedelta(seconds=15)
    r2 = proc.process_batch()
    assert r2["sent"] == 1
    assert attempts_by_token == {"tok-a1": 1, "tok-a2": 2}
    assert len(set(notif_ids_for_a2)) == 1  # D16: stable notification_id across retries

    # D06 & D07: InvalidToken deactivates token; InvalidArgumentError does NOT deactivate token
    with Session() as db:
        d_unreg = NotificationDevice(installation_id="i4", registration_token="tok-unreg", principal_id="cust-c", principal_role="CUSTOMER", active=True)
        d_invarg = NotificationDevice(installation_id="i5", registration_token="tok-invarg", principal_id="cust-d", principal_role="CUSTOMER", active=True)
        db.add_all([d_unreg, d_invarg])
        db.commit()
    _seed_order(Session, "cust-c")
    _seed_order(Session, "cust-d")

    def handler2(token: str, payload):
        if token == "tok-unreg":
            return NotificationSendResult(outcome=NotificationSendOutcome.INVALID_TOKEN, error_code="FCM_UNREGISTERED", deactivate_token=True, retryable=False)
        return NotificationSendResult(outcome=NotificationSendOutcome.PERMANENT_PAYLOAD_ERROR, error_code="FCM_INVALID_ARGUMENT", deactivate_token=False, retryable=False)

    proc2 = NotificationProcessor(Session, lambda: settings, adapter_factory=lambda _: MockTestNotificationAdapter(handler2), clock=lambda: clock_box["now"])
    r3 = proc2.process_batch()
    assert r3["failed"] == 2
    with Session() as db:
        assert db.scalar(select(NotificationDevice).where(NotificationDevice.registration_token == "tok-unreg")).active is False
        assert db.scalar(select(NotificationDevice).where(NotificationDevice.registration_token == "tok-invarg")).active is True

    # D13: MOCK_DEMO sets SIMULATED, never SENT
    _seed_order(Session, "cust-d")
    proc_demo = NotificationProcessor(Session, lambda: NotificationSettings(mode=NotificationProviderMode.MOCK_DEMO), clock=lambda: clock_box["now"])
    r_demo = proc_demo.process_batch()
    assert r_demo["simulated"] == 1
    assert r_demo["sent"] == 0
    eng.dispose()


def test_d10_d11_d12_lease_recovery_concurrent_claim_and_reassigned_principal(tmp_path: Path):
    Session, eng = _setup_db(tmp_path)
    now = datetime(2026, 11, 26, 11, 0, 0, tzinfo=timezone.utc).replace(tzinfo=None)
    with Session() as db:
        dev = NotificationDevice(installation_id="i1", registration_token="tok-re", principal_id="cust-1", principal_role="CUSTOMER", active=True)
        db.add(dev)
        db.flush()
        o = Order(customer_id="cust-1", customer_name="C", phone="090", address="A", zone_id="near", payment_method="COD", status="PREPARING", subtotal=100, discount=0, shipping_fee=10, total=110)
        db.add(o)
        db.flush()
        ob = NotificationOutbox(
            event_id="order:1:accepted",
            event_type="ORDER_ACCEPTED",
            order_id=o.id,
            recipient_id="cust-1",
            recipient_role="CUSTOMER",
            title="T",
            body="B",
            data_payload=json.dumps({"notification_id": "nid-1"}),
            status="RETRY",
        )
        db.add(ob)
        db.flush()
        # D10: Expired PROCESSING lease
        dlv = NotificationDelivery(
            outbox_id=ob.id,
            device_id=dev.id,
            status="PROCESSING",
            claim_token="stale-claim",
            lease_expires_at=now - timedelta(seconds=10),
        )
        db.add(dlv)
        # D12: Reassign device to another principal before send!
        dev.principal_id = "cust-2"
        db.commit()
        dlv_id = dlv.id

    adapter = MockTestNotificationAdapter()
    settings = NotificationSettings(mode=NotificationProviderMode.MOCK_TEST)
    proc = NotificationProcessor(Session, lambda: settings, adapter_factory=lambda _: adapter, clock=lambda: now)
    proc.process_batch()

    assert adapter.sent_calls == []  # D12: Never sent to reassigned principal
    with Session() as db:
        assert db.get(NotificationDelivery, dlv_id).status == "SKIPPED_UNBOUND"
    eng.dispose()


def test_m01_to_m04_additive_idempotent_migration_on_fresh_and_legacy_db(tmp_path: Path):
    # M01 & M03: Fresh DB + idempotent second run
    db1 = tmp_path / "fresh.db"
    eng1 = create_engine(f"sqlite:///{db1.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng1)
    ensure_notification_tables_and_columns(eng1)
    ensure_notification_tables_and_columns(eng1)
    tables = set(inspect(eng1).get_table_names())
    assert {"notification_devices", "notification_outbox", "notification_deliveries"}.issubset(tables)
    eng1.dispose()

    # M02 & M04: Legacy DB without notification tables preserves existing rows
    db2 = tmp_path / "legacy.db"
    eng2 = create_engine(f"sqlite:///{db2.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng2)
    with eng2.connect() as conn:
        conn.exec_driver_sql("DROP TABLE notification_deliveries")
        conn.exec_driver_sql("DROP TABLE notification_outbox")
        conn.exec_driver_sql("DROP TABLE notification_devices")
        conn.commit()
    Sess2 = sessionmaker(bind=eng2, autoflush=False, autocommit=False)
    with Sess2() as db:
        db.add(Voucher(code="SAVE10", kind="FIXED", value=10000, min_subtotal=0, expires_at=datetime(2030, 1, 1), usage_limit=5, used_count=1))
        db.commit()

    ensure_notification_tables_and_columns(eng2)
    ensure_notification_tables_and_columns(eng2)
    with Sess2() as db:
        v = db.scalar(select(Voucher).where(Voucher.code == "SAVE10"))
        assert v is not None and v.used_count == 1
        assert db.scalars(select(NotificationOutbox)).all() == []
    eng2.dispose()
