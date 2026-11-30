"""Binding ordering, logout tombstone, concurrency, and per-device payload tests (B01-B18)."""
from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import NotificationProviderMode, NotificationSettings
from app.database import Base, get_db
from app.main import app, ensure_notification_tables_and_columns
from app.models import Order
from app.notification_adapter import MockTestNotificationAdapter, NotificationSendOutcome, NotificationSendResult
from app.notification_models import (
    NotificationDelivery,
    NotificationDevice,
    NotificationInstallationBinding,
    NotificationOutbox,
)
from app.notification_routes import get_notification_settings
from app.notification_schemas import DeviceRegisterIn, DeviceUnregisterIn
from app.notification_service import NotificationProcessor, register_device, unregister_device


def _setup(tmp_path: Path):
    db_file = tmp_path / "binding_conc.db"
    url = f"sqlite:///{db_file.as_posix()}"
    eng = create_engine(url, connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=eng)
    ensure_notification_tables_and_columns(eng)

    def _override_db():
        with Session() as db:
            yield db

    cfg = NotificationSettings(mode=NotificationProviderMode.MOCK_TEST, demo_registration_enabled=True)
    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_notification_settings] = lambda: cfg
    return url, Session, eng, cfg


def test_b01_to_b08_binding_ordering_and_logout_tombstones(tmp_path: Path):
    url, Session, eng, _ = _setup(tmp_path)
    try:
        with TestClient(app) as client:
            # B01: Customer v1 -> Merchant v2 -> delayed Customer v1 rejected 409 without mutation
            assert client.post("/notifications/devices/register", json={
                "installation_id": "inst-1", "registration_token": "tok-c1-12345678",
                "principal_id": "customer-demo", "principal_role": "CUSTOMER", "binding_version": 1,
            }).status_code == 200
            assert client.post("/notifications/devices/register", json={
                "installation_id": "inst-1", "registration_token": "tok-m2-12345678",
                "principal_id": "merchant-demo", "principal_role": "MERCHANT", "binding_version": 2,
            }).status_code == 200

            r_stale = client.post("/notifications/devices/register", json={
                "installation_id": "inst-1", "registration_token": "tok-c1-12345678",
                "principal_id": "customer-demo", "principal_role": "CUSTOMER", "binding_version": 1,
            })
            assert r_stale.status_code == 409
            assert r_stale.json()["detail"]["code"] == "STALE_DEVICE_BINDING"

            # B02: Idempotent same version & same principal/token
            r_idem = client.post("/notifications/devices/register", json={
                "installation_id": "inst-1", "registration_token": "tok-m2-12345678",
                "principal_id": "merchant-demo", "principal_role": "MERCHANT", "binding_version": 2,
            })
            assert r_idem.status_code == 200
            assert r_idem.json()["binding_version"] == 2

            # B03: Equal-version conflicting principal rejected 409
            r_conf = client.post("/notifications/devices/register", json={
                "installation_id": "inst-1", "registration_token": "tok-m2-12345678",
                "principal_id": "customer-demo", "principal_role": "CUSTOMER", "binding_version": 2,
            })
            assert r_conf.status_code == 409
            assert r_conf.json()["detail"]["code"] == "DEVICE_BINDING_CONFLICT"

            # B05: Logout v2 -> replay register v2 rejected 409 (closed binding cannot reactivate)
            assert client.post("/notifications/devices/unregister", json={
                "installation_id": "inst-1", "binding_version": 2,
            }).status_code == 200
            r_replay = client.post("/notifications/devices/register", json={
                "installation_id": "inst-1", "registration_token": "tok-m2-12345678",
                "principal_id": "merchant-demo", "principal_role": "MERCHANT", "binding_version": 2,
            })
            assert r_replay.status_code == 409

            # B06: Unregister v3 arrives BEFORE delayed register v3 -> v3 tombstone blocks register v3
            assert client.post("/notifications/devices/unregister", json={
                "installation_id": "inst-tomb", "binding_version": 3,
            }).status_code == 200
            r_tomb = client.post("/notifications/devices/register", json={
                "installation_id": "inst-tomb", "registration_token": "tok-tomb-123456",
                "principal_id": "customer-demo", "principal_role": "CUSTOMER", "binding_version": 3,
            })
            assert r_tomb.status_code == 409

            # B07: Register v4 after logout v3 -> old unregister v3 does NOT deactivate v4
            assert client.post("/notifications/devices/register", json={
                "installation_id": "inst-tomb", "registration_token": "tok-tomb-v4-1234",
                "principal_id": "customer-demo", "principal_role": "CUSTOMER", "binding_version": 4,
            }).status_code == 200
            r_old_unreg = client.post("/notifications/devices/unregister", json={
                "installation_id": "inst-tomb", "binding_version": 3,
            })
            assert r_old_unreg.status_code == 200
            assert r_old_unreg.json()["deactivated_count"] == 0
            assert r_old_unreg.json()["active"] is True

        # B08: Restart engine -> durable high-water mark remains enforced
        eng.dispose()
        eng2 = create_engine(url, connect_args={"check_same_thread": False})
        Session2 = sessionmaker(bind=eng2, autoflush=False, autocommit=False)
        with Session2() as db:
            inst = db.get(NotificationInstallationBinding, "inst-tomb")
            assert inst is not None and inst.high_water_version == 4
        eng2.dispose()
    finally:
        app.dependency_overrides.clear()


def test_b09_to_b12_concurrent_registrations_and_token_ownership(tmp_path: Path):
    _, Session, eng, cfg = _setup(tmp_path)
    try:
        # B09: Concurrent v1 vs v2 on independent sessions -> v2 wins or stays active, never overwritten by v1
        barrier = threading.Barrier(2)
        outcomes: list[tuple[int, str]] = []

        def _worker(ver: int, role: str, pid: str, tok: str):
            with Session() as db:
                barrier.wait(timeout=5)
                try:
                    out = register_device(
                        db,
                        DeviceRegisterIn(
                            installation_id="inst-conc",
                            registration_token=tok,
                            principal_id=pid,
                            principal_role=role,
                            binding_version=ver,
                        ),
                        cfg,
                    )
                    outcomes.append((200, f"{out.principal_role}:{out.binding_version}"))
                except Exception as exc:
                    outcomes.append((getattr(exc, "status_code", 500), "CONFLICT"))

        t1 = threading.Thread(target=_worker, args=(1, "CUSTOMER", "customer-demo", "tok-conc-1-12345"))
        t2 = threading.Thread(target=_worker, args=(2, "MERCHANT", "merchant-demo", "tok-conc-2-12345"))
        t1.start(); t2.start()
        t1.join(timeout=8); t2.join(timeout=8)

        with Session() as db:
            inst = db.get(NotificationInstallationBinding, "inst-conc")
            active = db.scalars(
                select(NotificationDevice).where(NotificationDevice.installation_id == "inst-conc", NotificationDevice.active.is_(True))
            ).all()
            assert inst is not None and inst.high_water_version == 2
            assert len(active) == 1
            assert active[0].principal_role == "MERCHANT"
            assert active[0].binding_version == 2

        # B10: Concurrent equal-version conflicting principals -> exactly one succeeds (200) and one gets 409
        b10 = threading.Barrier(2)
        res10: list[int] = []

        def _eq_worker(role: str, pid: str, tok: str):
            with Session() as db:
                b10.wait(timeout=5)
                try:
                    register_device(
                        db,
                        DeviceRegisterIn(
                            installation_id="inst-eq",
                            registration_token=tok,
                            principal_id=pid,
                            principal_role=role,
                            binding_version=1,
                        ),
                        cfg,
                    )
                    res10.append(200)
                except Exception as exc:
                    res10.append(getattr(exc, "status_code", 500))

        te1 = threading.Thread(target=_eq_worker, args=("CUSTOMER", "customer-demo", "tok-eq-1-123456"))
        te2 = threading.Thread(target=_eq_worker, args=("MERCHANT", "merchant-demo", "tok-eq-2-123456"))
        te1.start(); te2.start()
        te1.join(timeout=8); te2.join(timeout=8)
        assert sorted(res10) == [200, 409]

        # B11 & B12: Cross-installation token ownership conflict rejected without mutating valid binding
        with Session() as db:
            register_device(
                db,
                DeviceRegisterIn(
                    installation_id="inst-owner",
                    registration_token="tok-shared-123456",
                    principal_id="customer-demo",
                    principal_role="CUSTOMER",
                    binding_version=1,
                ),
                cfg,
            )
            try:
                register_device(
                    db,
                    DeviceRegisterIn(
                        installation_id="inst-thief",
                        registration_token="tok-shared-123456",
                        principal_id="customer-demo",
                        principal_role="CUSTOMER",
                        binding_version=1,
                    ),
                    cfg,
                )
                assert False, "Expected 409 DEVICE_BINDING_CONFLICT"
            except Exception as exc:
                assert getattr(exc, "status_code", None) == 409
            owner_dev = db.scalar(select(NotificationDevice).where(NotificationDevice.installation_id == "inst-owner"))
            assert owner_dev is not None and owner_dev.active is True
    finally:
        app.dependency_overrides.clear()
        eng.dispose()


def test_b13_b14_b16_per_device_binding_payload_and_claimed_old_binding_skipped(tmp_path: Path):
    _, Session, eng, cfg = _setup(tmp_path)
    now = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc).replace(tzinfo=None)
    try:
        with Session() as db:
            d1 = NotificationDevice(installation_id="inst-d1", registration_token="tok-d1-12345678", principal_id="cust-1", principal_role="CUSTOMER", binding_version=2, active=True)
            d2 = NotificationDevice(installation_id="inst-d2", registration_token="tok-d2-12345678", principal_id="cust-1", principal_role="CUSTOMER", binding_version=5, active=True)
            db.add_all([d1, d2])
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
                data_payload=json.dumps({
                    "schema_version": "1",
                    "notification_id": "nid-stable-1",
                    "event_id": "order:1:accepted",
                    "event_type": "ORDER_ACCEPTED",
                    "order_id": str(o.id),
                    "recipient_role": "CUSTOMER",
                    "intended_recipient_id": "cust-1",
                    "channel_id": "d2c_order_updates",
                    "title": "T",
                    "body": "B",
                }),
                status="PENDING",
            )
            db.add(ob)
            db.commit()

        # B14: Multiple devices receive device-specific schema_version=2, installation_id, binding_version
        adapter = MockTestNotificationAdapter()
        proc = NotificationProcessor(Session, lambda: cfg, adapter_factory=lambda _: adapter, clock=lambda: now)
        res = proc.process_batch()
        assert res["sent"] == 2
        by_tok = {tok: payload.data for tok, payload in adapter.sent_calls}
        assert by_tok["tok-d1-12345678"]["schema_version"] == "2"
        assert by_tok["tok-d1-12345678"]["installation_id"] == "inst-d1"
        assert by_tok["tok-d1-12345678"]["binding_version"] == "2"
        assert by_tok["tok-d2-12345678"]["installation_id"] == "inst-d2"
        assert by_tok["tok-d2-12345678"]["binding_version"] == "5"

        # B13: Claimed delivery for old binding_version=5 when device rotated to binding_version=6 -> SKIPPED_UNBOUND
        with Session() as db:
            d2_row = db.scalar(select(NotificationDevice).where(NotificationDevice.installation_id == "inst-d2"))
            ob2 = NotificationOutbox(
                event_id="order:1:ready", event_type="ORDER_READY", order_id=1,
                recipient_id="cust-1", recipient_role="CUSTOMER", title="T", body="B",
                data_payload=json.dumps({"notification_id": "nid-2"}), status="RETRY",
            )
            db.add(ob2)
            db.flush()
            dlv_old = NotificationDelivery(
                outbox_id=ob2.id, device_id=d2_row.id, target_binding_version=5,
                status="RETRY", attempt_count=0,
            )
            db.add(dlv_old)
            d2_row.binding_version = 6  # Rotated/rebound before send
            db.commit()
            dlv_old_id = dlv_old.id

        adapter2 = MockTestNotificationAdapter()
        proc2 = NotificationProcessor(Session, lambda: cfg, adapter_factory=lambda _: adapter2, clock=lambda: now)
        proc2.process_batch()
        assert [tok for tok, _ in adapter2.sent_calls] == ["tok-d1-12345678"]
        with Session() as db:
            assert db.get(NotificationDelivery, dlv_old_id).status == "SKIPPED_UNBOUND"
    finally:
        app.dependency_overrides.clear()
        eng.dispose()
