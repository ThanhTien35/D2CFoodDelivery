import base64
import json
import secrets
import threading

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.ahamove_client import AhaMoveClient
from app.ahamove_orders import AhaMoveOrderService
from app.ahamove_shipping import AhaMoveShippingService
from app.config import Settings, load_settings
from app.database import Base, get_db
from app.delivery_models import DeliveryCreationAttempt, Shipment
from app.delivery_routes import get_ahamove_service_factory, get_delivery_settings
from app.delivery_tracking_models import TrackingEvent
from app.main import app, ensure_delivery_tables_and_columns, ensure_order_shipping_columns
from app.models import Order
from app.seed import seed_data


def _make_jwt(exp: int = 2_000_000_000) -> str:
    h = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    p = base64.urlsafe_b64encode(json.dumps({"iss": "aha", "exp": exp}).encode()).rstrip(b"=").decode()
    return f"{h}.{p}.sig"


def _staging_settings(mode: str = "AHAMOVE_STAGING") -> Settings:
    return load_settings(
        env={
            "DELIVERY_PROVIDER_MODE": mode,
            "AHAMOVE_ALLOW_PRODUCTION": "true" if mode == "AHAMOVE_PRODUCTION" else "false",
            "AHAMOVE_API_KEY": "fake_stg_secret",
            "AHAMOVE_MOBILE": "84901234567",
            "AHAMOVE_SERVICE_GROUP": "BIKE",
            "STORE_PICKUP_NAME": "D2C Store",
            "STORE_PICKUP_PHONE": "0901111111",
            "STORE_PICKUP_ADDRESS": "123 Duong Mau, Quan 1, TP Ho Chi Minh",
            "STORE_PICKUP_LAT": "10.7769",
            "STORE_PICKUP_LNG": "106.7009",
        }
    )


def _seed_ready_ahamove_order(
    db,
    *,
    status: str = "READY",
    provider: str = "AhaMove",
    environment: str = "AHAMOVE_STAGING",
    payment_method: str = "COD",
    subtotal: int = 140000,
    discount: int = 14000,
    shipping_fee: int = 21000,
    cod_snapshot: int | None = 126000,
    provider_pm: str | None = "CASH_BY_RECIPIENT",
    item_val: int | None = 126000,
    service_id: str | None = "SGN-BIKE",
    quote_id: str | None = None,
) -> Order:
    net = subtotal - discount
    resolved_qid = quote_id if quote_id is not None else (f"q_real_{secrets.token_hex(4)}" if provider == "AhaMove" else None)
    order = Order(
        customer_id="customer-demo",
        customer_name="Nguyen Van A",
        phone="0901234567",
        address="227 Nguyen Van Cu, Quan 5, TP Ho Chi Minh",
        zone_id="",
        payment_method=payment_method,
        status=status,
        subtotal=subtotal,
        discount=discount,
        shipping_fee=shipping_fee,
        total=net + shipping_fee,
        shipping_provider=provider,
        shipping_environment=environment,
        quote_id=resolved_qid,
        shipping_service_id=service_id,
        delivery_lat=10.7623,
        delivery_lng=106.6812,
        delivery_distance_km=3.08,
        pickup_name_snapshot="D2C Store",
        pickup_phone_snapshot="0901111111",
        pickup_address_snapshot="123 Duong Mau, Quan 1, TP Ho Chi Minh",
        pickup_lat_snapshot=10.7769,
        pickup_lng_snapshot=106.7009,
        cod_amount_snapshot=cod_snapshot,
        provider_payment_method_snapshot=provider_pm,
        item_value_snapshot=item_val,
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    return order


@pytest.fixture
def delivery_ctx():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    ensure_order_shipping_columns(engine)
    ensure_delivery_tables_and_columns(engine)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    with SessionLocal() as db:
        seed_data(db)

    state = {
        "settings": _staging_settings(),
        "estimate_fee": 21000,
        "estimate_resp": None,
        "create_resp": None,
        "detail_resp": None,
        "lookup_resp": None,
        "calls": [],
        "create_payloads": [],
        "on_before_create": None,
    }

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        state["calls"].append((req.method, path))

        if path == "/v3/orders/estimates":
            custom = state["estimate_resp"]
            if callable(custom):
                return custom(req)
            if custom is not None:
                return custom
            fee = state["estimate_fee"]
            return httpx.Response(
                200,
                json=[{"service_id": "SGN-BIKE", "data": {"distance": 3.08, "duration": 1080, "total_fee": fee, "total_price": fee}}],
            )

        if path == "/v3/orders" and req.method == "POST":
            payload = json.loads(req.content)
            state["create_payloads"].append(payload)
            if callable(state["on_before_create"]):
                state["on_before_create"](payload)
            custom = state["create_resp"]
            if callable(custom):
                return custom(req)
            if custom is not None:
                return custom
            return httpx.Response(
                200,
                json={
                    "order_id": "24AHA1",
                    "status": "ASSIGNING",
                    "shared_link": "https://expressstg.ahamove.com/s/24AHA1",
                    "order": {"_id": "24AHA1", "status": "ASSIGNING", "total_fee": 21000, "currency": "VND"},
                },
            )

        if path.startswith("/v3/orders/tracks/"):
            custom = state["lookup_resp"]
            if callable(custom):
                return custom(req)
            if custom is not None:
                return custom
            return httpx.Response(200, json=[])

        if path.startswith("/v3/orders/") and req.method == "GET":
            custom = state["detail_resp"]
            if callable(custom):
                return custom(req)
            if custom is not None:
                return custom
            return httpx.Response(200, json={"_id": "24AHA1", "status": "ASSIGNING", "total_fee": 21000, "currency": "VND"})

        return httpx.Response(404, json={})

    def override_db():
        with SessionLocal() as db:
            yield db

    def factory(cfg: Settings):
        c = AhaMoveClient(cfg, transport=httpx.MockTransport(handler), clock=lambda: 1000.0)
        return c, AhaMoveShippingService(c, cfg), AhaMoveOrderService(c, cfg)

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_delivery_settings] = lambda: state["settings"]
    app.dependency_overrides[get_ahamove_service_factory] = lambda: factory

    with TestClient(app) as client:
        yield client, state, SessionLocal

    app.dependency_overrides.clear()
    engine.dispose()


# ---------------------------------------------------------------------------
# A & B: Provider Selection, Eligibility & Snapshot Mapping
# ---------------------------------------------------------------------------


def test_provider_selection_eligibility_and_production_blocked(delivery_ctx):
    client, state, SessionLocal = delivery_ctx
    with SessionLocal() as db:
        o_pending = _seed_ready_ahamove_order(db, status="PENDING")
        o_legacy = _seed_ready_ahamove_order(db, provider="Mock Delivery", environment="MOCK_TEST", cod_snapshot=None, provider_pm=None)
        o_ready = _seed_ready_ahamove_order(db)

    assert client.post(f"/merchant/orders/{o_pending.id}/call-shipper", json={}).status_code == 409
    assert client.post(f"/merchant/orders/{o_legacy.id}/call-shipper", json={}).status_code == 409

    state["settings"] = _staging_settings(mode="AHAMOVE_PRODUCTION")
    r_prod = client.post(f"/merchant/orders/{o_ready.id}/call-shipper", json={})
    assert r_prod.status_code == 403
    assert r_prod.json()["detail"]["code"] == "PRODUCTION_CREATE_ORDER_DISABLED"
    assert state["calls"] == []


def test_snapshot_mapping_and_assigning_without_fake_driver(delivery_ctx):
    client, state, SessionLocal = delivery_ctx
    with SessionLocal() as db:
        order = _seed_ready_ahamove_order(db)

    res = client.post(f"/merchant/orders/{order.id}/call-shipper", json={"delivery_note": "Goi truoc"})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["provider"] == "AhaMove"
    assert body["provider_order_id"] == "24AHA1"
    assert body["provider_status"] == "ASSIGNING"
    assert body["status"] == "SEARCHING_DRIVER"  # NOT DRIVER_ASSIGNED!
    assert body["driver_name"] is None
    assert body["driver_phone"] is None
    assert body["driver_plate"] is None
    assert body["cod_amount"] == 126000
    assert body["provider_fee_snapshot"] == 21000
    assert body["fee_reconciliation_status"] == "MATCHED"

    p = state["create_payloads"][0]
    assert p["service_id"] == "SGN-BIKE"
    assert p["payment_method"] == "CASH_BY_RECIPIENT"
    assert p["path"][1]["cod"] == 126000
    assert p["path"][1]["item_value"] == 126000
    assert p["path"][1]["remarks"] == "Goi truoc"
    assert p["path"][1]["tracking_number"].startswith(f"D2C-{order.id}-")


# ---------------------------------------------------------------------------
# C: Pre-create & Post-create Fee Verification
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("new_fee", [26000, 18000])
def test_pre_create_fee_mismatch_blocks_create_order(delivery_ctx, new_fee):
    client, state, SessionLocal = delivery_ctx
    with SessionLocal() as db:
        order = _seed_ready_ahamove_order(db, shipping_fee=21000)

    state["estimate_fee"] = new_fee
    res = client.post(f"/merchant/orders/{order.id}/call-shipper", json={})
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "SHIPPING_FEE_CHANGED"
    assert state["create_payloads"] == []
    with SessionLocal() as db:
        assert db.query(Shipment).filter_by(order_id=order.id).count() == 0
        assert db.get(Order, order.id).total == 147000


def test_post_create_fee_mismatch_persists_provider_id_without_mutating_customer_total(delivery_ctx):
    client, state, SessionLocal = delivery_ctx
    with SessionLocal() as db:
        order = _seed_ready_ahamove_order(db, shipping_fee=21000)

    state["create_resp"] = httpx.Response(
        200,
        json={
            "order_id": "24MISMATCH",
            "status": "ASSIGNING",
            "order": {"_id": "24MISMATCH", "status": "ASSIGNING", "total_fee": 25000, "currency": "VND"},
        },
    )
    res = client.post(f"/merchant/orders/{order.id}/call-shipper", json={})
    assert res.status_code == 200
    body = res.json()
    assert body["provider_order_id"] == "24MISMATCH"
    assert body["provider_fee_snapshot"] == 25000
    assert body["fee_reconciliation_status"] == "MISMATCH"
    with SessionLocal() as db:
        o = db.get(Order, order.id)
        assert o.shipping_fee == 21000
        assert o.total == 147000


# ---------------------------------------------------------------------------
# D: Durable Attempt & Concurrency
# ---------------------------------------------------------------------------


def test_attempt_persisted_before_post_and_blocks_restart_or_race(delivery_ctx):
    client, state, SessionLocal = delivery_ctx
    with SessionLocal() as db:
        order = _seed_ready_ahamove_order(db)

    observed_pre_post = {}

    def _inspect_before_post(payload):
        with SessionLocal() as db2:
            att = db2.query(DeliveryCreationAttempt).filter_by(order_id=order.id).one()
            observed_pre_post["state"] = att.state
            observed_pre_post["ref"] = att.tracking_reference

    state["on_before_create"] = _inspect_before_post
    res = client.post(f"/merchant/orders/{order.id}/call-shipper", json={})
    assert res.status_code == 200
    assert observed_pre_post["state"] == "CREATING"
    assert observed_pre_post["ref"] == res.json()["creation_attempt_ref"]

    # Calling again returns existing Shipment with 0 new POSTs
    res2 = client.post(f"/merchant/orders/{order.id}/call-shipper", json={})
    assert res2.status_code == 200
    assert len(state["create_payloads"]) == 1


def test_concurrent_call_shipper_sends_only_one_provider_create(tmp_path):
    db_file = tmp_path / "concurrent_ship.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(eng)
    ensure_order_shipping_columns(eng)
    ensure_delivery_tables_and_columns(eng)
    LocalSession = sessionmaker(bind=eng, expire_on_commit=False)
    with LocalSession() as db:
        seed_data(db)
        order = _seed_ready_ahamove_order(db)

    post_calls = 0
    lock = threading.Lock()

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal post_calls
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        if req.url.path == "/v3/orders/estimates":
            return httpx.Response(
                200,
                json=[{"service_id": "SGN-BIKE", "data": {"distance": 3.08, "duration": 1080, "total_fee": 21000, "total_price": 21000}}],
            )
        with lock:
            post_calls += 1
        return httpx.Response(200, json={"order_id": "24CONC", "status": "ASSIGNING", "order": {"_id": "24CONC", "status": "ASSIGNING", "total_fee": 21000, "currency": "VND"}})

    def override_db():
        with LocalSession() as db:
            yield db

    def factory(cfg: Settings):
        c = AhaMoveClient(cfg, transport=httpx.MockTransport(handler), clock=lambda: 1000.0)
        return c, AhaMoveShippingService(c, cfg), AhaMoveOrderService(c, cfg)

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_delivery_settings] = lambda: _staging_settings()
    app.dependency_overrides[get_ahamove_service_factory] = lambda: factory

    barrier = threading.Barrier(2)
    statuses: list[int] = []

    def _call():
        with TestClient(app) as c:
            barrier.wait()
            r = c.post(f"/merchant/orders/{order.id}/call-shipper", json={})
            statuses.append(r.status_code)

    t1 = threading.Thread(target=_call)
    t2 = threading.Thread(target=_call)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    app.dependency_overrides.clear()
    eng.dispose()

    assert post_calls == 1
    assert 200 in statuses
    assert all(s in (200, 409) for s in statuses)


# ---------------------------------------------------------------------------
# E & F: Unknown Outcome & Reconciliation
# ---------------------------------------------------------------------------


def test_timeout_produces_unknown_outcome_and_reconcile_recovers_without_post(delivery_ctx):
    client, state, SessionLocal = delivery_ctx
    with SessionLocal() as db:
        order = _seed_ready_ahamove_order(db)

    def timeout_fn(req):
        raise httpx.ReadTimeout("read timeout", request=req)

    state["create_resp"] = timeout_fn
    res = client.post(f"/merchant/orders/{order.id}/call-shipper", json={})
    assert res.status_code == 502
    ref = res.json()["detail"]["tracking_reference"]
    assert res.json()["detail"]["creation_state"] == "UNKNOWN_OUTCOME"

    # Subsequent call-shipper MUST be blocked!
    blocked = client.post(f"/merchant/orders/{order.id}/call-shipper", json={})
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "RECONCILIATION_REQUIRED"
    assert len(state["create_payloads"]) == 1

    # Reconcile when lookup returns 404 -> still not reconciled, NO new POST
    state["lookup_resp"] = httpx.Response(404, json={"code": "ORDER_NOT_FOUND"})
    r404 = client.post(f"/merchant/orders/{order.id}/reconcile-shipment")
    assert r404.status_code == 200
    assert r404.json()["reconciled"] is False

    # Reconcile when lookup returns 1 matching candidate -> links Shipment!
    state["lookup_resp"] = httpx.Response(
        200,
        json=[
            {
                "_id": "24REC1",
                "status": "ACCEPTED",
                "service_id": "SGN-BIKE",
                "payment_method": "CASH_BY_RECIPIENT",
                "supplier_id": "SUP-1",
                "supplier_name": "Nguyen Tai Xe",
                "total_fee": 21000,
                "currency": "VND",
                "path": [{}, {"tracking_number": ref}],
            }
        ],
    )
    r_ok = client.post(f"/merchant/orders/{order.id}/reconcile-shipment")
    assert r_ok.status_code == 200
    assert r_ok.json()["reconciled"] is True
    assert r_ok.json()["provider_order_id"] == "24REC1"
    assert r_ok.json()["shipment"]["status"] == "DRIVER_ASSIGNED"
    assert len(state["create_payloads"]) == 1


def test_reconcile_multiple_candidates_marks_conflict(delivery_ctx):
    client, state, SessionLocal = delivery_ctx
    with SessionLocal() as db:
        order = _seed_ready_ahamove_order(db)
        att = DeliveryCreationAttempt(
            order_id=order.id,
            tracking_reference="D2C-MULTI-REF",
            state="UNKNOWN_OUTCOME",
            provider_environment="AHAMOVE_STAGING",
        )
        db.add(att)
        db.commit()

    state["lookup_resp"] = httpx.Response(
        200,
        json=[
            {"_id": "ORD-A", "status": "CANCELLED", "path": [{}, {"tracking_number": "D2C-MULTI-REF"}]},
            {"_id": "ORD-B", "status": "ASSIGNING", "path": [{}, {"tracking_number": "D2C-MULTI-REF"}]},
        ],
    )
    res = client.post(f"/merchant/orders/{order.id}/reconcile-shipment")
    assert res.status_code == 200
    assert res.json()["reconciled"] is False
    assert res.json()["creation_state"] == "RECONCILIATION_CONFLICT"


# ---------------------------------------------------------------------------
# H: SQLite Legacy Migration
# ---------------------------------------------------------------------------


def test_sqlite_legacy_shipments_migration_rebuilds_nullable_and_preserves_fk():
    eng = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with eng.connect() as conn:
        conn.exec_driver_sql("CREATE TABLE orders (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO orders (id) VALUES (1)")
        conn.exec_driver_sql(
            """
            CREATE TABLE shipments (
                id INTEGER PRIMARY KEY,
                order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
                provider VARCHAR(60) NOT NULL,
                tracking_code VARCHAR(60) NOT NULL UNIQUE,
                status VARCHAR(32) NOT NULL,
                pickup_name VARCHAR(120) NOT NULL,
                pickup_phone VARCHAR(20) NOT NULL,
                pickup_address TEXT NOT NULL,
                recipient_name VARCHAR(120) NOT NULL,
                recipient_phone VARCHAR(20) NOT NULL,
                recipient_address TEXT NOT NULL,
                delivery_note TEXT NOT NULL,
                cod_amount INTEGER NOT NULL,
                driver_name VARCHAR(120) NOT NULL,
                driver_phone VARCHAR(20) NOT NULL,
                driver_plate VARCHAR(30) NOT NULL,
                created_at DATETIME NOT NULL,
                updated_at DATETIME NOT NULL
            )
            """
        )
        conn.exec_driver_sql(
            "INSERT INTO shipments VALUES (1, 1, 'Mock Delivery', 'D2C-MOCK-000001', 'DRIVER_ASSIGNED', "
            "'Store', '0900000000', 'Addr', 'Cust', '0901234567', 'Dest', '', 65000, "
            "'Tai xe Demo 01', '0900000001', '59-A1 123.45', '2026-01-01', '2026-01-01')"
        )
        conn.exec_driver_sql(
            "CREATE TABLE tracking_events (id INTEGER PRIMARY KEY, shipment_id INTEGER REFERENCES shipments(id), status VARCHAR(32), message TEXT, created_at DATETIME)"
        )
        conn.exec_driver_sql("INSERT INTO tracking_events VALUES (1, 1, 'DRIVER_ASSIGNED', 'ok', '2026-01-01')")
        conn.commit()

    ensure_delivery_tables_and_columns(eng)
    ensure_delivery_tables_and_columns(eng)  # Idempotent second run

    with eng.connect() as conn:
        cols = {row[1]: row for row in conn.exec_driver_sql("PRAGMA table_info(shipments)").fetchall()}
        assert cols["driver_name"][3] == 0  # nullable!
        assert cols["driver_phone"][3] == 0
        assert cols["driver_plate"][3] == 0
        assert "provider_order_id" in cols
        row = conn.execute(text("SELECT provider, driver_name, provider_order_id FROM shipments WHERE id = 1")).fetchone()
        assert row == ("Mock Delivery", "Tai xe Demo 01", None)
        ev = conn.execute(text("SELECT shipment_id FROM tracking_events WHERE id = 1")).fetchone()
        assert ev == (1,)
        assert conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall() == []
    eng.dispose()


# ---------------------------------------------------------------------------
# P05-C-FIX-01: FIX-01, FIX-02, FIX-03, FIX-04, FIX-05 Tests
# ---------------------------------------------------------------------------


def test_fix01_and_fix02_mock_advance_blocked_and_nullable_tracking_works(delivery_ctx):
    client, state, SessionLocal = delivery_ctx
    with SessionLocal() as db:
        order = _seed_ready_ahamove_order(db)

    # Create real AhaMove shipment (SEARCHING_DRIVER, driver fields = None)
    r_ship = client.post(f"/merchant/orders/{order.id}/call-shipper", json={})
    assert r_ship.status_code == 200

    # FIX-02: GET /orders/{id}/tracking works with nullable driver fields
    r_trk = client.get(f"/orders/{order.id}/tracking")
    assert r_trk.status_code == 200, r_trk.text
    t_body = r_trk.json()
    assert t_body["status"] == "SEARCHING_DRIVER"
    assert t_body["provider"] == "AhaMove"
    assert t_body["provider_order_id"] == "24AHA1"
    assert t_body["driver_name"] is None
    assert t_body["driver_phone"] is None
    assert t_body["driver_plate"] is None

    # FIX-01: Mock advance blocked in AHAMOVE_STAGING mode
    r_adv1 = client.patch(f"/mock-driver/orders/{order.id}/advance", json={"action": "arrive_pickup"})
    assert r_adv1.status_code == 403
    assert r_adv1.json()["detail"]["code"] == "MOCK_ADVANCE_NOT_ALLOWED"

    # FIX-01: Even if mode is switched to MOCK_TEST, real AhaMove shipment is STILL blocked!
    state["settings"] = load_settings(env={"DELIVERY_PROVIDER_MODE": "MOCK_TEST"})
    r_adv2 = client.patch(f"/mock-driver/orders/{order.id}/advance", json={"action": "arrive_pickup"})
    assert r_adv2.status_code == 403
    assert r_adv2.json()["detail"]["code"] == "MOCK_ADVANCE_NOT_ALLOWED"

    # FIX-01: Unknown provenance shipment (non-D2C-MOCK tracking_code) is blocked in MOCK_TEST
    with SessionLocal() as db:
        o2 = _seed_ready_ahamove_order(db, provider="Mock Delivery", environment="MOCK_TEST", cod_snapshot=65000, provider_pm=None, item_val=None, quote_id=None)
        s2 = Shipment(
            order_id=o2.id, provider="Mock Delivery", tracking_code="UNKNOWN-REF-1",
            status="DRIVER_ASSIGNED", pickup_name="S", pickup_phone="0900000000", pickup_address="A",
            recipient_name="C", recipient_phone="0901234567", recipient_address="D",
            cod_amount=65000, driver_name="D", driver_phone="090", driver_plate="59",
        )
        db.add(s2)
        db.commit()
    r_adv3 = client.patch(f"/mock-driver/orders/{o2.id}/advance", json={"action": "arrive_pickup"})
    assert r_adv3.status_code == 403

    # Verify zero mutations occurred on real shipment
    with SessionLocal() as db:
        assert db.get(Shipment, r_ship.json()["id"]).status == "SEARCHING_DRIVER"
        assert db.query(TrackingEvent).filter_by(shipment_id=r_ship.json()["id"]).count() == 1


def test_fix03_atomic_order_status_and_dispatch_concurrency_file_sqlite(tmp_path):
    from app.schemas import StatusUpdate
    from app.services import change_status

    db_file = tmp_path / "fix03_race.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(eng)
    ensure_order_shipping_columns(eng)
    ensure_delivery_tables_and_columns(eng)
    LocalSession = sessionmaker(bind=eng, expire_on_commit=False)

    with LocalSession() as db:
        seed_data(db)
        o_rej_first = _seed_ready_ahamove_order(db, status="PENDING")
        o_race = _seed_ready_ahamove_order(db, status="READY")
        o_unknown = _seed_ready_ahamove_order(db, status="READY")
        db.add(DeliveryCreationAttempt(
            order_id=o_unknown.id, tracking_reference="D2C-UNK-1",
            state="UNKNOWN_OUTCOME", provider_environment="AHAMOVE_STAGING",
        ))
        db.commit()

    # A. Reject before dispatch -> order becomes REJECTED, call_shipper blocked with 0 POSTs
    with LocalSession() as db:
        o = db.get(Order, o_rej_first.id)
        change_status(db, o, StatusUpdate(action="reject", reason="Het mon"))
        assert db.get(Order, o_rej_first.id).status == "REJECTED"

    # E. Status change blocked when UNKNOWN_OUTCOME attempt exists
    with LocalSession() as db:
        o_u = db.get(Order, o_unknown.id)
        o_u.status = "PENDING"
        db.commit()
        with pytest.raises(Exception) as exc_u:
            change_status(db, o_u, StatusUpdate(action="reject", reason="Try reject"))
        assert exc_u.value.status_code == 409

    # C. During PREPARING (before CREATING), if another connection moves order out of READY, CREATING is blocked!
    post_calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal post_calls
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        if req.url.path == "/v3/orders/estimates":
            # Simulate concurrent order cancellation/change on a SEPARATE SQLite connection during estimate!
            with LocalSession() as db_other:
                db_other.execute(text("UPDATE orders SET status = 'CANCELLED' WHERE id = :oid"), {"oid": o_race.id})
                db_other.commit()
            return httpx.Response(
                200,
                json=[{"service_id": "SGN-BIKE", "data": {"distance": 3.08, "duration": 1080, "total_fee": 21000, "total_price": 21000}}],
            )
        post_calls += 1
        return httpx.Response(200, json={})

    def override_db():
        with LocalSession() as db:
            yield db

    def factory(cfg: Settings):
        c = AhaMoveClient(cfg, transport=httpx.MockTransport(handler), clock=lambda: 1000.0)
        return c, AhaMoveShippingService(c, cfg), AhaMoveOrderService(c, cfg)

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_delivery_settings] = lambda: _staging_settings()
    app.dependency_overrides[get_ahamove_service_factory] = lambda: factory

    with TestClient(app) as client:
        r_rej = client.post(f"/merchant/orders/{o_rej_first.id}/call-shipper", json={})
        assert r_rej.status_code == 409
        r_race = client.post(f"/merchant/orders/{o_race.id}/call-shipper", json={})
        assert r_race.status_code == 409
        assert r_race.json()["detail"]["code"] == "ORDER_NO_LONGER_READY"

    app.dependency_overrides.clear()
    eng.dispose()
    assert post_calls == 0


@pytest.mark.parametrize(
    "cand_override,expected_state,expected_msg_part",
    [
        ({"service_id": "SGN-TRUCK"}, "RECONCILIATION_CONFLICT", "SERVICE_ID_MISMATCH"),
        ({"payment_method": "CASH"}, "RECONCILIATION_CONFLICT", "PAYMENT_METHOD_MISMATCH"),
        ({"path": [{}, {"tracking_number": "D2C-REC-REF", "cod": 99999}]}, "RECONCILIATION_CONFLICT", "COD_AMOUNT_MISMATCH"),
        ({"path": [{}, {"tracking_number": "D2C-REC-REF", "item_value": 50000}]}, "RECONCILIATION_CONFLICT", "ITEM_VALUE_MISMATCH"),
        ({"path": [{}, {"tracking_number": "D2C-REC-REF", "mobile": "0988888888"}]}, "RECONCILIATION_CONFLICT", "DROPOFF_PHONE_MISMATCH"),
        ({"path": [{}, {"tracking_number": "D2C-OTHER-REF"}]}, "RECONCILIATION_CONFLICT", "TRACKING_REFERENCE_MISMATCH"),
        ({"service_id": None, "payment_method": None}, "UNKNOWN_OUTCOME", "INSUFFICIENT_CORROBORATING_METADATA"),
    ],
)
def test_fix04_reconcile_rejects_mismatched_or_insufficient_candidate(
    delivery_ctx, cand_override, expected_state, expected_msg_part
):
    client, state, SessionLocal = delivery_ctx
    with SessionLocal() as db:
        order = _seed_ready_ahamove_order(db)
        db.add(DeliveryCreationAttempt(
            order_id=order.id, tracking_reference="D2C-REC-REF",
            state="UNKNOWN_OUTCOME", provider_environment="AHAMOVE_STAGING",
        ))
        db.commit()

    base_cand = {
        "_id": "24CAND",
        "status": "ASSIGNING",
        "service_id": "SGN-BIKE",
        "payment_method": "CASH_BY_RECIPIENT",
        "path": [{}, {"tracking_number": "D2C-REC-REF"}],
    }
    base_cand.update(cand_override)
    state["lookup_resp"] = httpx.Response(200, json=[base_cand])

    res = client.post(f"/merchant/orders/{order.id}/reconcile-shipment")
    assert res.status_code == 200
    body = res.json()
    assert body["reconciled"] is False
    assert body["creation_state"] == expected_state
    assert expected_msg_part in body["message"]
    with SessionLocal() as db:
        assert db.query(Shipment).filter_by(order_id=order.id).count() == 0


def test_fix05_post_create_commit_failure_preserves_provider_id_and_blocks_recreate(delivery_ctx, monkeypatch):
    client, state, SessionLocal = delivery_ctx
    with SessionLocal() as db:
        order = _seed_ready_ahamove_order(db)

    from sqlalchemy.orm import Session
    orig_commit = Session.commit
    fail_next = {"flag": False}

    def _on_before_create(payload):
        fail_next["flag"] = True

    def failing_commit(self):
        if fail_next["flag"]:
            fail_next["flag"] = False
            raise RuntimeError("simulated DB failure after provider created order")
        return orig_commit(self)

    state["on_before_create"] = _on_before_create
    monkeypatch.setattr(Session, "commit", failing_commit)

    res = client.post(f"/merchant/orders/{order.id}/call-shipper", json={})
    monkeypatch.undo()
    assert res.status_code == 500
    assert res.json()["detail"]["provider_order_id"] == "24AHA1"

    with SessionLocal() as db:
        att = db.query(DeliveryCreationAttempt).filter_by(order_id=order.id).one()
        assert att.state == "UNKNOWN_OUTCOME"
        assert att.provider_order_id == "24AHA1"
        assert db.query(Shipment).filter_by(order_id=order.id).count() == 0

    # Subsequent call-shipper blocked (no duplicate POST /v3/orders)
    blocked = client.post(f"/merchant/orders/{order.id}/call-shipper", json={})
    assert blocked.status_code == 409
    assert len(state["create_payloads"]) == 1
