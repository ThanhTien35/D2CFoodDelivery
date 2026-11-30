"""Tests for P07-B AhaMove Staging webhook authentication, validation, and coalescing."""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import database as db_mod
from app.config import ProviderMode, Settings, load_settings
from app.delivery_models import Shipment
from app.delivery_routes import get_delivery_settings
from app.delivery_tracking_models import TrackingEvent
from app.main import app, ensure_delivery_tables_and_columns, ensure_order_shipping_columns
from app.models import Base, Order


def _make_webhook_settings(
    *,
    mode: ProviderMode = ProviderMode.AHAMOVE_STAGING,
    enabled: bool = True,
    auth_mode: str = "BEARER_TOKEN",
    secret: str | None = "fake-webhook-secret-p07b",
) -> Settings:
    return Settings(
        provider_mode=mode,
        allow_production=False,
        ahamove_api_key="test-api-key",
        ahamove_mobile="0912345678",
        webhook_enabled=enabled,
        webhook_auth_mode=auth_mode,
        webhook_secret=secret,
    )


def _setup_db(tmp_path: Path):
    db_file = tmp_path / "wh_test.db"
    url = "sqlite:///" + str(db_file).replace("\\", "/")
    eng = create_engine(url, connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=eng)
    return eng, Session


def _seed_shipment(
    Session,
    *,
    provider: str = "AhaMove",
    env: str = "AHAMOVE_STAGING",
    provider_order_id: str | None = "26WH01",
) -> tuple[int, int]:
    with Session() as db:
        order = Order(
            customer_id="cust-wh",
            customer_name="WH Cust",
            phone="0900000001",
            address="227 Nguyen Van Cu",
            zone_id="AHAMOVE",
            payment_method="COD",
            status="READY",
            subtotal=45000,
            discount=0,
            shipping_fee=21000,
            total=66000,
        )
        db.add(order)
        db.flush()
        ship = Shipment(
            order_id=order.id,
            provider=provider,
            tracking_code=f"D2C-{order.id}-WH",
            status="SEARCHING_DRIVER",
            pickup_name="Store",
            pickup_phone="0912345678",
            pickup_address="7/28 Thanh Thai",
            recipient_name="WH Cust",
            recipient_phone="0900000001",
            recipient_address="227 Nguyen Van Cu",
            delivery_note="",
            cod_amount=45000,
            provider_order_id=provider_order_id,
            provider_status="ASSIGNING",
            provider_environment=env,
        )
        db.add(ship)
        db.flush()
        db.add(TrackingEvent(shipment_id=ship.id, status="SEARCHING_DRIVER", message="Init"))
        db.commit()
        return order.id, ship.id


def _client(Session, settings: Settings) -> TestClient:
    def _override_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[db_mod.get_db] = _override_db
    app.dependency_overrides[get_delivery_settings] = lambda: settings
    return TestClient(app)


@pytest.fixture(autouse=True)
def _cleanup():
    yield
    app.dependency_overrides.clear()


def test_config_defaults_disabled_and_fails_closed():
    s = load_settings(env={"DELIVERY_PROVIDER_MODE": "AHAMOVE_STAGING", "AHAMOVE_API_KEY": "k1", "AHAMOVE_MOBILE": "0912345678"})
    assert s.webhook_enabled is False
    assert s.polling_enabled is False
    assert s.webhook_secret is None

    s_reuse = _make_webhook_settings(secret="test-api-key")
    with pytest.raises(Exception, match="AHAMOVE_API_KEY"):
        s_reuse.validate_webhook_config()


def test_webhook_authentication_fail_closed(tmp_path: Path):
    _, Session = _setup_db(tmp_path)
    _seed_shipment(Session)

    # Disabled
    with _client(Session, _make_webhook_settings(enabled=False)) as c:
        r = c.post("/webhooks/ahamove/staging", json={"_id": "26WH01"})
        assert r.status_code == 503

    # Missing secret -> fail closed
    with _client(Session, _make_webhook_settings(secret=None)) as c:
        r = c.post("/webhooks/ahamove/staging", headers={"Authorization": "Bearer anything"}, json={"_id": "26WH01"})
        assert r.status_code == 503

    # Missing / malformed / wrong Bearer header
    with _client(Session, _make_webhook_settings()) as c:
        assert c.post("/webhooks/ahamove/staging", json={"_id": "26WH01"}).status_code == 401
        assert c.post("/webhooks/ahamove/staging", headers={"Authorization": "Basic abc"}, json={"_id": "26WH01"}).status_code == 401
        r_wrong = c.post("/webhooks/ahamove/staging", headers={"Authorization": "Bearer wrong-secret"}, json={"_id": "26WH01"})
        assert r_wrong.status_code == 401
        assert "fake-webhook-secret-p07b" not in r_wrong.text


def test_webhook_callback_validation_and_stop_level_safety(tmp_path: Path):
    _, Session = _setup_db(tmp_path)
    _, sid = _seed_shipment(Session, provider_order_id="26WH01")
    _seed_shipment(Session, provider="Mock Delivery", env="MOCK_DEMO", provider_order_id=None)

    headers = {"Authorization": "Bearer fake-webhook-secret-p07b"}
    with _client(Session, _make_webhook_settings()) as c:
        # Invalid JSON
        assert c.post("/webhooks/ahamove/staging", headers=headers, content=b"{bad",).status_code == 400
        # Oversized body
        assert c.post("/webhooks/ahamove/staging", headers=headers, content=b"{" + b" " * 70000 + b"}").status_code == 413
        # Missing _id
        assert c.post("/webhooks/ahamove/staging", headers=headers, json={"status": "COMPLETED"}).status_code == 400
        # Unknown or stop-level suffix (-1) must NOT mutate Shipment
        r_stop = c.post("/webhooks/ahamove/staging", headers=headers, json={"_id": "26WH01-1", "status": "COMPLETED"})
        assert r_stop.status_code == 202
        assert r_stop.json()["queued"] is False

    with Session() as db:
        ship = db.get(Shipment, sid)
        assert ship.status == "SEARCHING_DRIVER"
        assert ship.sync_pending is False


def test_webhook_persists_durable_pending_sync_and_coalesces_duplicates(tmp_path: Path):
    _, Session = _setup_db(tmp_path)
    _, sid = _seed_shipment(Session, provider_order_id="26WH01")

    headers = {"Authorization": "Bearer fake-webhook-secret-p07b"}
    with _client(Session, _make_webhook_settings()) as c:
        # Callback claiming COMPLETED must NOT directly set DELIVERED
        r1 = c.post("/webhooks/ahamove/staging", headers=headers, json={"_id": "26WH01", "status": "COMPLETED"})
        assert r1.status_code == 202
        assert r1.json()["queued"] is True

        r2 = c.post("/webhooks/ahamove/staging", headers=headers, json={"_id": "26WH01", "status": "COMPLETED"})
        assert r2.status_code == 202
        assert r2.json()["queued"] is True

    with Session() as db:
        ship = db.get(Shipment, sid)
        assert ship.status == "SEARCHING_DRIVER"  # not mutated directly by unverified callback
        assert ship.sync_pending is True
        assert ship.sync_requested_generation == 2
        assert db.scalars(select(Shipment)).all().__len__() == 1


def test_migration_idempotence_for_p07b_sync_columns(tmp_path: Path):
    eng, _ = _setup_db(tmp_path)
    ensure_order_shipping_columns(eng)
    ensure_delivery_tables_and_columns(eng)
    ensure_delivery_tables_and_columns(eng)
    with eng.connect() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(shipments)").fetchall()}
        assert {
            "sync_pending",
            "sync_requested_generation",
            "sync_processed_generation",
            "sync_requested_at",
            "next_sync_at",
            "sync_failure_count",
            "last_sync_error_code",
        }.issubset(cols)
    eng.dispose()
