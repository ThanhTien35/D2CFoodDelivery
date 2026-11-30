"""Tests for P07-A AhaMove provider lifecycle sync & OrderOut delivery summary."""
from __future__ import annotations

import os
import tempfile
import threading
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app import database as db_mod
from app.ahamove_client import AhaMoveClient
from app.ahamove_orders import AhaMoveOrderService
from app.ahamove_shipping import AhaMoveShippingService
from app.config import ProviderMode, Settings
from app.delivery_models import DeliveryCreationAttempt, Shipment
from app.delivery_routes import get_ahamove_service_factory, get_delivery_settings
from app.delivery_tracking_models import TrackingEvent
from app.main import app, get_provider_settings
from app.models import Food, FoodSize, Order


def _make_settings(mode: ProviderMode = ProviderMode.AHAMOVE_STAGING) -> Settings:
    return Settings(
        provider_mode=mode,
        allow_production=(mode == ProviderMode.AHAMOVE_PRODUCTION),
        ahamove_api_key="test-staging-key",
        ahamove_mobile="0912345678",
        ahamove_service_group="BIKE",
        store_pickup_name="Test Store",
        store_pickup_phone="0912345678",
        store_pickup_address="7/28 Thanh Thai, Q10, HCM",
    )


def _setup_isolated_db(tmp_path: Path):
    db_file = tmp_path / "sync_test.db"
    url = "sqlite:///" + str(db_file).replace("\\", "/")
    eng = create_engine(url, connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    db_mod.Base.metadata.create_all(bind=eng)
    return eng, Session, url


def _seed_order_and_shipment(
    Session,
    *,
    order_status: str = "READY",
    ship_provider: str = "AhaMove",
    ship_env: str | None = "AHAMOVE_STAGING",
    prov_order_id: str | None = "26SYNC1",
    ship_status: str = "SEARCHING_DRIVER",
    prov_status: str | None = "ASSIGNING",
    customer_id: str = "cust-1",
    with_shipment: bool = True,
    attempt_state: str | None = "CREATED",
) -> tuple[int, int | None]:
    with Session() as db:
        order = Order(
            customer_id=customer_id,
            customer_name="D2C Test",
            phone="0900000001",
            address="227 Nguyen Van Cu",
            zone_id="AHAMOVE",
            payment_method="COD",
            status=order_status,
            subtotal=45000,
            discount=0,
            shipping_fee=21000,
            total=66000,
            shipping_provider=ship_provider,
            shipping_environment=ship_env,
            shipping_service_id="SGN-BIKE",
            cod_amount_snapshot=45000,
            provider_payment_method_snapshot="CASH_BY_RECIPIENT",
            item_value_snapshot=45000,
        )
        db.add(order)
        db.flush()
        if attempt_state is not None:
            db.add(
                DeliveryCreationAttempt(
                    order_id=order.id,
                    tracking_reference=f"D2C-{order.id}-REF",
                    state=attempt_state,
                    provider_environment=ship_env or "AHAMOVE_STAGING",
                    provider_order_id=prov_order_id,
                )
            )
        ship_id = None
        if with_shipment:
            ship = Shipment(
                order_id=order.id,
                provider=ship_provider,
                tracking_code=f"D2C-{order.id}-REF",
                status=ship_status,
                pickup_name="Test Store",
                pickup_phone="0912345678",
                pickup_address="7/28 Thanh Thai",
                recipient_name="D2C Test",
                recipient_phone="0900000001",
                recipient_address="227 Nguyen Van Cu",
                delivery_note="",
                cod_amount=45000,
                provider_order_id=prov_order_id,
                provider_status=prov_status,
                provider_environment=ship_env,
                provider_fee_snapshot=21000,
                creation_attempt_ref=f"D2C-{order.id}-REF" if prov_order_id else None,
                fee_reconciliation_status="MATCHED",
            )
            db.add(ship)
            db.flush()
            db.add(TrackingEvent(shipment_id=ship.id, status=ship_status, message="Initial"))
            ship_id = ship.id
        db.commit()
        return order.id, ship_id


def _make_client_with_handler(Session, handler, mode: ProviderMode = ProviderMode.AHAMOVE_STAGING):
    settings = _make_settings(mode)

    def _override_db():
        db = Session()
        try:
            yield db
        finally:
            db.close()

    def _factory(s: Settings):
        client = AhaMoveClient(s, transport=httpx.MockTransport(handler))
        return client, AhaMoveShippingService(client, s), AhaMoveOrderService(client, s)

    app.dependency_overrides[db_mod.get_db] = _override_db
    app.dependency_overrides[get_delivery_settings] = lambda: settings
    app.dependency_overrides[get_provider_settings] = lambda: settings
    app.dependency_overrides[get_ahamove_service_factory] = lambda: _factory
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clear_overrides():
    yield
    app.dependency_overrides.clear()


def test_sync_eligibility_blocks_mock_unknown_missing_id_and_production(tmp_path: Path):
    _, Session, _ = _setup_isolated_db(tmp_path)
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(f"{req.method} {req.url.path}")
        return httpx.Response(200, json={})

    oid_mock, _ = _seed_order_and_shipment(
        Session, ship_provider="Mock Delivery", ship_env="MOCK_DEMO", prov_order_id=None, attempt_state=None
    )
    oid_unk, _ = _seed_order_and_shipment(
        Session, ship_provider="Other", ship_env="AHAMOVE_STAGING", prov_order_id="26U", attempt_state=None
    )
    oid_noid, _ = _seed_order_and_shipment(
        Session, ship_provider="AhaMove", ship_env="AHAMOVE_STAGING", prov_order_id=None, attempt_state=None
    )

    with _make_client_with_handler(Session, handler) as client:
        assert client.post("/merchant/orders/9999/sync-shipment").status_code == 404
        assert client.post(f"/merchant/orders/{oid_mock}/sync-shipment").status_code == 409
        assert client.post(f"/merchant/orders/{oid_unk}/sync-shipment").status_code == 409
        assert client.post(f"/merchant/orders/{oid_noid}/sync-shipment").status_code == 409

    with _make_client_with_handler(Session, handler, mode=ProviderMode.AHAMOVE_PRODUCTION) as client:
        r_prod = client.post(f"/merchant/orders/{oid_noid}/sync-shipment")
        assert r_prod.status_code == 403
        assert r_prod.json()["detail"]["code"] == "PRODUCTION_SYNC_DISABLED"

    assert calls == []


def test_sync_idempotence_lifecycle_driver_reassignment_and_financial_integrity(tmp_path: Path):
    _, Session, _ = _setup_isolated_db(tmp_path)
    oid, sid = _seed_order_and_shipment(Session)

    detail_payloads: list[dict] = [
        # 1. Still ASSIGNING -> no duplicate event
        {"_id": "26SYNC1", "status": "ASSIGNING", "total_fee": 21000, "currency": "VND"},
        # 2. ACCEPTED (BOARDED) -> DRIVER_ASSIGNED + 1 event + driver name/supplier_id
        {
            "_id": "26SYNC1",
            "status": "ACCEPTED",
            "sub_status": "BOARDED",
            "supplier_id": "SUP-A",
            "supplier_name": "Tai Xe A",
            "accept_time": 1700000100,
            "total_fee": 21000,
            "currency": "VND",
        },
        # 3. Reassigned back to ASSIGNING with explicit null supplier -> clears old driver!
        {
            "_id": "26SYNC1",
            "status": "ASSIGNING",
            "supplier_id": None,
            "supplier_name": None,
            "accept_time": 1700000200,
            "total_fee": 25000,  # fee discrepancy!
            "currency": "VND",
        },
        # 4. COMPLETED without drop-off evidence -> COMPLETED_UNVERIFIED (not DELIVERED)
        {
            "_id": "26SYNC1",
            "status": "COMPLETED",
            "supplier_id": "SUP-B",
            "supplier_name": "Tai Xe B",
            "complete_time": 1700000300,
            "total_fee": 25000,
            "currency": "VND",
            "path": [{}, {"tracking_number": f"D2C-{oid}-REF"}],
        },
        # 5. COMPLETED with dropoff COMPLETED -> DELIVERED
        {
            "_id": "26SYNC1",
            "status": "COMPLETED",
            "supplier_id": "SUP-B",
            "supplier_name": "Tai Xe B",
            "complete_time": 1700000400,
            "total_fee": 25000,
            "currency": "VND",
            "path": [{}, {"tracking_number": f"D2C-{oid}-REF", "status": "COMPLETED"}],
        },
    ]
    idx = {"i": 0}
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(f"{req.method} {req.url.path}")
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": "tok-stg"})
        body = detail_payloads[idx["i"]]
        idx["i"] += 1
        return httpx.Response(200, json=body)

    with _make_client_with_handler(Session, handler) as client:
        # 1. ASSIGNING -> ASSIGNING (idempotent: changed=False, event_created=False)
        r1 = client.post(f"/merchant/orders/{oid}/sync-shipment")
        assert r1.status_code == 200
        assert r1.json()["changed"] is False
        assert r1.json()["event_created"] is False

        # 2. ASSIGNING -> ACCEPTED (DRIVER_ASSIGNED)
        r2 = client.post(f"/merchant/orders/{oid}/sync-shipment")
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["current_status"] == "DRIVER_ASSIGNED"
        assert d2["event_created"] is True
        assert d2["driver_name"] == "Tai Xe A"
        assert d2["driver_phone"] is None  # supplier_id never mapped to phone
        assert d2["driver_plate"] is None  # never fabricated
        assert d2["provider_supplier_id"] == "SUP-A"

        # 3. Reassigned back to ASSIGNING -> clears driver & flags fee discrepancy without mutating Order.total
        r3 = client.post(f"/merchant/orders/{oid}/sync-shipment")
        assert r3.status_code == 200
        d3 = r3.json()
        assert d3["current_status"] == "SEARCHING_DRIVER"
        assert d3["driver_name"] is None
        assert d3["provider_supplier_id"] is None
        assert d3["fee_reconciliation_status"] == "MISMATCH"
        assert d3["discrepancy_code"] == "PROVIDER_FEE_MISMATCH"

        # 4. COMPLETED without dropoff status -> COMPLETED_UNVERIFIED
        r4 = client.post(f"/merchant/orders/{oid}/sync-shipment")
        assert r4.status_code == 200
        assert r4.json()["current_status"] == "COMPLETED_UNVERIFIED"

        # 5. COMPLETED with dropoff COMPLETED -> DELIVERED
        r5 = client.post(f"/merchant/orders/{oid}/sync-shipment")
        assert r5.status_code == 200
        assert r5.json()["current_status"] == "DELIVERED"

    # Verify DB invariants
    with Session() as db:
        order = db.get(Order, oid)
        ship = db.get(Shipment, sid)
        events = db.scalars(select(TrackingEvent).where(TrackingEvent.shipment_id == sid)).all()
        assert order.total == 66000
        assert order.shipping_fee == 21000
        assert order.cod_amount_snapshot == 45000
        assert ship.provider_fee_snapshot == 21000  # original creation fee preserved
        assert ship.latest_provider_fee_snapshot == 25000
        assert len(events) == 5  # 1 initial + 4 meaningful transitions (step 1 created 0)
    assert all(c.startswith("GET /v3/orders/") or c == "POST /v3/accounts/token" for c in calls)


def test_stale_response_and_concurrent_sync_protection(tmp_path: Path):
    _, Session, _ = _setup_isolated_db(tmp_path)
    oid, sid = _seed_order_and_shipment(Session)

    barrier = threading.Barrier(2)

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": "tok-stg"})
        barrier.wait(timeout=5)
        return httpx.Response(
            200,
            json={"_id": "26SYNC1", "status": "ACCEPTED", "supplier_id": "SUP-1", "supplier_name": "Driver 1"},
        )

    results = []
    with _make_client_with_handler(Session, handler) as client:
        def _call():
            results.append(client.post(f"/merchant/orders/{oid}/sync-shipment").status_code)

        t1 = threading.Thread(target=_call)
        t2 = threading.Thread(target=_call)
        t1.start()
        t2.start()
        t1.join(timeout=8)
        t2.join(timeout=8)

    # Exactly one wins (200) and one is rejected as stale/concurrent (409)
    assert sorted(results) == [200, 409]
    with Session() as db:
        events = db.scalars(select(TrackingEvent).where(TrackingEvent.shipment_id == sid)).all()
        assert len(events) == 2  # Initial + 1 ACCEPTED (no duplicate event)


def test_stale_provider_timestamp_rejected(tmp_path: Path):
    _, Session, _ = _setup_isolated_db(tmp_path)
    oid, sid = _seed_order_and_shipment(Session)
    with Session() as db:
        ship = db.get(Shipment, sid)
        ship.provider_event_time = 1700000500
        db.commit()

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": "tok-stg"})
        return httpx.Response(
            200,
            json={"_id": "26SYNC1", "status": "ACCEPTED", "accept_time": 1700000100},
        )

    with _make_client_with_handler(Session, handler) as client:
        r = client.post(f"/merchant/orders/{oid}/sync-shipment")
        assert r.status_code == 409
        assert r.json()["detail"]["code"] == "STALE_PROVIDER_EVENT"


def test_order_out_delivery_summary_covers_all_states_without_provider_calls(tmp_path: Path):
    _, Session, _ = _setup_isolated_db(tmp_path)
    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        calls.append(req.url.path)
        return httpx.Response(500)

    # 1. No shipment / no attempt
    oid_clean, _ = _seed_order_and_shipment(Session, with_shipment=False, attempt_state=None, customer_id="c-a")
    # 2. READY + SEARCHING_DRIVER
    oid_search, _ = _seed_order_and_shipment(Session, order_status="READY", ship_status="SEARCHING_DRIVER", prov_status="ASSIGNING", customer_id="c-a")
    # 3. UNKNOWN_OUTCOME without shipment
    oid_unk, _ = _seed_order_and_shipment(Session, with_shipment=False, attempt_state="UNKNOWN_OUTCOME", prov_order_id=None, customer_id="c-b")
    # 4. RECONCILIATION_CONFLICT without shipment
    oid_conf, _ = _seed_order_and_shipment(Session, with_shipment=False, attempt_state="RECONCILIATION_CONFLICT", prov_order_id=None, customer_id="c-b")

    with _make_client_with_handler(Session, handler) as client:
        all_orders = client.get("/orders").json()
        by_id = {o["id"]: o for o in all_orders}

        assert by_id[oid_clean]["has_shipment"] is False
        assert by_id[oid_clean]["delivery_action_blocked"] is False
        assert by_id[oid_clean]["delivery_creation_state"] is None

        assert by_id[oid_search]["status"] == "READY"
        assert by_id[oid_search]["shipment_status"] == "SEARCHING_DRIVER"
        assert by_id[oid_search]["shipment_provider"] == "AhaMove"
        assert by_id[oid_search]["provider_order_id"] == "26SYNC1"
        assert by_id[oid_search]["has_shipment"] is True
        assert by_id[oid_search]["delivery_action_blocked"] is True

        assert by_id[oid_unk]["has_shipment"] is False
        assert by_id[oid_unk]["delivery_creation_state"] == "UNKNOWN_OUTCOME"
        assert by_id[oid_unk]["delivery_action_blocked"] is True

        assert by_id[oid_conf]["delivery_creation_state"] == "RECONCILIATION_CONFLICT"
        assert by_id[oid_conf]["delivery_action_blocked"] is True

        # Customer filter preserved
        ca_orders = client.get("/orders", params={"customer_id": "c-a"}).json()
        assert {o["id"] for o in ca_orders} == {oid_clean, oid_search}

        # GET tracking never calls provider
        r_trk = client.get(f"/orders/{oid_search}/tracking")
        assert r_trk.status_code == 200

    assert calls == []


def test_migration_idempotence_and_sub_status_return_cancelled_unknown(tmp_path: Path):
    from sqlalchemy import create_engine, text
    from app.main import ensure_delivery_tables_and_columns, ensure_order_shipping_columns
    from app.models import Base

    db_file = tmp_path / "mig_test.db"
    url = "sqlite:///" + str(db_file).replace("\\", "/")
    eng = create_engine(url, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=eng)
    ensure_order_shipping_columns(eng)
    ensure_delivery_tables_and_columns(eng)
    # Second run must be idempotent
    ensure_delivery_tables_and_columns(eng)
    with eng.connect() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(shipments)").fetchall()}
        assert {"provider_sub_status", "latest_provider_fee_snapshot", "provider_event_time", "last_synced_at", "sync_version"}.issubset(cols)
    eng.dispose()

    # Verify IN PROCESS / IN_RETURN / RETURNED / CANCELLED / UNKNOWN mapping via sync
    _, Session, _ = _setup_isolated_db(tmp_path)
    oid, _ = _seed_order_and_shipment(Session)
    seq = iter([
        {"_id": "26SYNC1", "status": "IN PROCESS", "supplier_id": "SUP-1", "supplier_name": "Driver"},
        {"_id": "26SYNC1", "status": "IN PROCESS", "sub_status": "IN_RETURN", "supplier_id": "SUP-1", "supplier_name": "Driver"},
        {"_id": "26SYNC1", "status": "COMPLETED", "sub_status": "RETURNED", "supplier_id": "SUP-1", "supplier_name": "Driver"},
        {"_id": "26SYNC1", "status": "CANCELLED"},
        {"_id": "26SYNC1", "status": "WEIRD_NEW_STATE"},
    ])

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": "tok-stg"})
        return httpx.Response(200, json=next(seq))

    with _make_client_with_handler(Session, handler) as client:
        assert client.post(f"/merchant/orders/{oid}/sync-shipment").json()["current_status"] == "DELIVERING"
        assert client.post(f"/merchant/orders/{oid}/sync-shipment").json()["current_status"] == "RETURNING"
        assert client.post(f"/merchant/orders/{oid}/sync-shipment").json()["current_status"] == "RETURNED"
        assert client.post(f"/merchant/orders/{oid}/sync-shipment").json()["current_status"] == "CANCELLED"
        assert client.post(f"/merchant/orders/{oid}/sync-shipment").json()["current_status"] == "PROVIDER_UNKNOWN"


def test_f02_shipment_cancellation_decoupled_from_ready_food_order(tmp_path: Path):
    """C01-C05: Provider CANCELLED cancels Shipment only; READY Order & financials remain intact."""
    from app.delivery_models import DeliveryCreationAttempt
    from app.services import attach_order_delivery_summaries

    _, Session, _ = _setup_isolated_db(tmp_path)
    oid, sid = _seed_order_and_shipment(Session)

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": "tok-stg"})
        return httpx.Response(
            200,
            json={
                "_id": "26SYNC1",
                "status": "CANCELLED",
                "total_pay": 21000,
                "cod": 45000,
                "path": [{}, {"tracking_number": f"D2C-{oid}-REF"}],
            },
        )

    with _make_client_with_handler(Session, handler) as client:
        # C01: First CANCELLED sync
        r1 = client.post(f"/merchant/orders/{oid}/sync-shipment")
        assert r1.status_code == 200
        d1 = r1.json()
        assert d1["current_status"] == "CANCELLED"
        assert d1["raw_provider_status"] == "CANCELLED"
        assert d1["changed"] is True
        assert d1["event_created"] is True

        # C02: Repeated CANCELLED sync must not create duplicate TrackingEvent
        r2 = client.post(f"/merchant/orders/{oid}/sync-shipment")
        assert r2.status_code == 200
        d2 = r2.json()
        assert d2["current_status"] == "CANCELLED"
        assert d2["changed"] is False
        assert d2["event_created"] is False

    with Session() as db:
        order = db.get(Order, oid)
        ship = db.get(Shipment, sid)
        attempt = db.scalar(select(DeliveryCreationAttempt).where(DeliveryCreationAttempt.order_id == oid))
        events = db.scalars(select(TrackingEvent).where(TrackingEvent.shipment_id == sid).order_by(TrackingEvent.id)).all()

        # C01 & C04: Order stays READY and financials unchanged
        assert order.status == "READY"
        assert order.subtotal == 45000
        assert order.discount == 0
        assert order.shipping_fee == 21000
        assert order.total == 66000
        assert order.cod_amount_snapshot == 45000
        assert order.item_value_snapshot == 45000
        assert order.provider_payment_method_snapshot == "CASH_BY_RECIPIENT"

        # Shipment cancelled, identity & attempt preserved
        assert ship.status == "CANCELLED"
        assert ship.provider_status == "CANCELLED"
        assert ship.provider_order_id == "26SYNC1"
        assert attempt is not None and attempt.state == "CREATED"
        assert len(events) == 2
        assert events[-1].status == "CANCELLED"

        # C05: Summary keeps has_shipment=True and delivery_action_blocked=True
        summaries = attach_order_delivery_summaries(db, [order])
        assert summaries[0].has_shipment is True
        assert summaries[0].delivery_action_blocked is True
        assert summaries[0].shipment_status == "CANCELLED"


def test_f02_independently_cancelled_order_not_resurrected_and_unverified_not_delivered(tmp_path: Path):
    """C03, C06, C07: Terminal Order is never resurrected; only verified DELIVERED marks Order DELIVERED."""
    _, Session, _ = _setup_isolated_db(tmp_path)
    oid_cancelled, _ = _seed_order_and_shipment(Session)
    with Session() as db:
        o = db.get(Order, oid_cancelled)
        o.status = "CANCELLED"
        db.commit()

    def handler_cancelled(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": "tok-stg"})
        return httpx.Response(200, json={"_id": "26SYNC1", "status": "ACCEPTED", "supplier_id": "SUP-1", "supplier_name": "TX"})

    with _make_client_with_handler(Session, handler_cancelled) as client:
        r = client.post(f"/merchant/orders/{oid_cancelled}/sync-shipment")
        assert r.status_code == 200
        assert r.json()["current_status"] == "DRIVER_ASSIGNED"

    with Session() as db:
        assert db.get(Order, oid_cancelled).status == "CANCELLED"

    # C06 & C07: COMPLETED_UNVERIFIED / RETURNING / RETURNED do not mark Order DELIVERED; verified COMPLETED does
    sub_dir = tmp_path / "sub"
    sub_dir.mkdir(parents=True, exist_ok=True)
    _, Session2, _ = _setup_isolated_db(sub_dir)
    oid2, _ = _seed_order_and_shipment(Session2)
    payloads = iter([
        {"_id": "26SYNC1", "status": "COMPLETED"},
        {"_id": "26SYNC1", "status": "IN PROCESS", "sub_status": "IN_RETURN"},
        {"_id": "26SYNC1", "status": "COMPLETED", "sub_status": "RETURNED"},
        {"_id": "26SYNC1", "status": "COMPLETED", "path": [{}, {"status": "COMPLETED"}]},
    ])

    def handler_deliv(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": "tok-stg"})
        return httpx.Response(200, json=next(payloads))

    with _make_client_with_handler(Session2, handler_deliv) as client:
        assert client.post(f"/merchant/orders/{oid2}/sync-shipment").json()["current_status"] == "COMPLETED_UNVERIFIED"
        with Session2() as db:
            assert db.get(Order, oid2).status == "READY"

        assert client.post(f"/merchant/orders/{oid2}/sync-shipment").json()["current_status"] == "RETURNING"
        with Session2() as db:
            assert db.get(Order, oid2).status == "READY"

        assert client.post(f"/merchant/orders/{oid2}/sync-shipment").json()["current_status"] == "RETURNED"
        with Session2() as db:
            assert db.get(Order, oid2).status == "READY"

        assert client.post(f"/merchant/orders/{oid2}/sync-shipment").json()["current_status"] == "DELIVERED"
        with Session2() as db:
            assert db.get(Order, oid2).status == "DELIVERED"

