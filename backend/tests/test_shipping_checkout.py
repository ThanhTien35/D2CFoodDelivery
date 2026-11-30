import base64
import json
import threading
from datetime import datetime, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.database as database_module
from app.ahamove_client import AhaMoveClient
from app.ahamove_shipping import AhaMoveShippingService
from app.config import ProviderMode, Settings, load_settings
from app.database import Base, get_db, resolve_database_url
from app.delivery_models import Shipment
from app.main import (
    app,
    ensure_order_shipping_columns,
    get_provider_settings,
    get_quote_store,
    get_shipping_quote_service,
)
from app.models import Order, Voucher
from app.schemas import OrderCreate
from app.seed import seed_data
from app.services import create_order
from app.shipping_quote_service import (
    QuoteCapacityError,
    QuoteStore,
    ShippingQuoteService,
)
from app.store_models import StoreSettings


def _make_jwt(exp: int = 2_000_000_000) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(json.dumps({"iss": "aha", "exp": exp}).encode()).rstrip(b"=").decode()
    return f"{header}.{payload}.sig"


def _ahamove_settings(**overrides: str) -> Settings:
    env = {
        "DELIVERY_PROVIDER_MODE": "AHAMOVE_STAGING",
        "AHAMOVE_API_KEY": "fake_stg_key",
        "AHAMOVE_MOBILE": "84901234567",
        "AHAMOVE_SERVICE_GROUP": "BIKE",
        "STORE_PICKUP_NAME": "D2C Test Shop",
        "STORE_PICKUP_PHONE": "0901112223",
        "STORE_PICKUP_ADDRESS": "100 Duong Test, Quan 1, TP HCM",
    }
    env.update(overrides)
    return load_settings(env=env)


def _default_items():
    return [{"food_id": 1, "size_id": 2, "topping_ids": [1], "note": "It cay", "quantity": 2}]


def _quote_payload(**overrides):
    data = {
        "customer_id": "customer-demo",
        "customer_name": "Khach Demo",
        "phone": "0912345678",
        "address": "200 Duong Dich, Quan 3, TP HCM",
        "payment_method": "COD",
        "items": _default_items(),
        "voucher_code": None,
    }
    data.update(overrides)
    return data


def _order_payload(quote_id: str | None, **overrides):
    data = {
        "customer_id": "customer-demo",
        "customer_name": "Khach Demo",
        "phone": "0912345678",
        "address": "200 Duong Dich, Quan 3, TP HCM",
        "quote_id": quote_id,
        "payment_method": "COD",
        "voucher_code": None,
        "items": _default_items(),
    }
    data.update(overrides)
    return data


class _Clock:
    def __init__(self, initial: float = 1000.0) -> None:
        self.now = initial

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def env_ctx():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, expire_on_commit=False)
    with TestingSession() as db:
        seed_data(db)

    clock = _Clock(1000.0)
    store = QuoteStore(ttl_seconds=300.0, clock=clock)
    state: dict = {
        "settings": _ahamove_settings(),
        "calls": [],
        "estimate_payloads": [],
        "estimate_response": httpx.Response(
            200,
            json=[
                {
                    "service_id": "SGN-BIKE",
                    "data": {"distance": 4.2, "duration": 1100, "total_fee": 33000, "total_price": 33000},
                }
            ],
        ),
    }

    def handler(request: httpx.Request) -> httpx.Response:
        state["calls"].append((request.method, request.url.path))
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        state["estimate_payloads"].append(json.loads(request.content))
        resp = state["estimate_response"]
        if callable(resp):
            return resp(request)
        return resp

    def factory(cfg: Settings):
        client = AhaMoveClient(cfg, transport=httpx.MockTransport(handler), clock=clock)
        return client, AhaMoveShippingService(client, cfg)

    def override_db():
        with TestingSession() as db:
            yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_provider_settings] = lambda: state["settings"]
    app.dependency_overrides[get_quote_store] = lambda: store
    app.dependency_overrides[get_shipping_quote_service] = lambda: ShippingQuoteService(
        state["settings"], store, ahamove_service_factory=factory
    )

    with TestClient(app) as client:
        yield client, state, store, clock, TestingSession

    app.dependency_overrides.clear()
    engine.dispose()


# ---------------------------------------------------------------------------
# Shipping Quotation & FIX-01 Server-Authoritative COD Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("fee,dist", [(19000, 1.5), (63000, 9.8)])
def test_post_shipping_quote_dynamic_provider_values(env_ctx, fee, dist):
    client, state, _, _, _ = env_ctx
    state["estimate_response"] = httpx.Response(
        200,
        json=[{"service_id": "SGN-BIKE", "data": {"distance": dist, "duration": 800, "total_fee": fee, "total_price": fee}}],
    )
    res = client.post("/shipping/quote", json=_quote_payload())
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["provider"] == "AhaMove"
    assert body["environment"] == "AHAMOVE_STAGING"
    assert body["is_mock"] is False
    assert body["service_id"] == "SGN-BIKE"
    assert body["shipping_fee"] == fee
    assert body["distance_km"] == dist
    assert body["address_verification_status"] == "ADDRESS_ONLY_UNVERIFIED"
    assert body["quote_id"].startswith("q_")


def test_fix01_server_authoritative_cod_and_rejects_client_cod(env_ctx):
    client, state, _, _, _ = env_ctx

    # Client cannot supply arbitrary cod_amount or item_value
    assert client.post("/shipping/quote", json=_quote_payload(cod_amount=1000)).status_code == 422
    assert client.post("/shipping/quote", json=_quote_payload(item_value=1000)).status_code == 422

    # COD with WELCOME10: subtotal=140000, discount=14000 -> net goods=126000 (no double shipping!)
    res_cod = client.post("/shipping/quote", json=_quote_payload(voucher_code="WELCOME10", payment_method="COD"))
    assert res_cod.status_code == 200
    cod_body = res_cod.json()
    assert cod_body["subtotal"] == 140000
    assert cod_body["discount"] == 14000
    assert cod_body["net_goods_value"] == 126000
    assert cod_body["shipping_fee"] == 33000
    assert cod_body["total"] == 159000
    assert cod_body["cod_amount"] == 126000
    assert cod_body["provider_payment_method"] == "CASH_BY_RECIPIENT"
    est_cod_payload = state["estimate_payloads"][-1]
    assert est_cod_payload["payment_method"] == "CASH_BY_RECIPIENT"
    assert est_cod_payload["path"][1]["cod"] == 126000
    assert est_cod_payload["path"][1]["item_value"] == 126000

    # MOCK_PREPAID: estimate COD must be omitted (0), payment_method=CASH, item_value=140000
    res_pre = client.post("/shipping/quote", json=_quote_payload(payment_method="MOCK_PREPAID"))
    assert res_pre.status_code == 200
    pre_body = res_pre.json()
    assert pre_body["subtotal"] == 140000
    assert pre_body["discount"] == 0
    assert pre_body["net_goods_value"] == 140000
    assert pre_body["shipping_fee"] == 33000
    assert pre_body["total"] == 173000
    assert pre_body["cod_amount"] == 0
    assert pre_body["provider_payment_method"] == "CASH"
    est_pre_payload = state["estimate_payloads"][-1]
    assert est_pre_payload["payment_method"] == "CASH"
    assert "cod" not in est_pre_payload["path"][1]
    assert est_pre_payload["path"][1]["item_value"] == 140000


def test_fix06_timezone_aware_quote_timestamps(env_ctx):
    client, _, _, _, _ = env_ctx
    res = client.post("/shipping/quote", json=_quote_payload())
    assert res.status_code == 200
    body = res.json()
    assert body["quoted_at"].endswith("Z") or "+00:00" in body["quoted_at"]
    assert body["expires_at"].endswith("Z") or "+00:00" in body["expires_at"]
    q_dt = datetime.fromisoformat(body["quoted_at"].replace("Z", "+00:00"))
    e_dt = datetime.fromisoformat(body["expires_at"].replace("Z", "+00:00"))
    assert q_dt.tzinfo == timezone.utc
    assert e_dt.tzinfo == timezone.utc
    assert (e_dt - q_dt).total_seconds() == 300.0


def test_post_shipping_quote_with_coordinates_marks_unverified_coords_provided(env_ctx):
    client, _, _, _, _ = env_ctx
    res = client.post("/shipping/quote", json=_quote_payload(lat=10.80, lng=106.71))
    assert res.status_code == 200
    assert res.json()["address_verification_status"] == "COORDINATES_PROVIDED"


def test_legacy_get_quote_blocked_in_ahamove_mode(env_ctx):
    client, _, _, _, _ = env_ctx
    res = client.get("/shipping/quote", params={"zone_id": "near"})
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "LEGACY_ZONE_QUOTE_DISABLED"


def test_quote_missing_pickup_or_service_group_fails_without_fallback(env_ctx):
    client, state, _, _, _ = env_ctx
    state["settings"] = _ahamove_settings(STORE_PICKUP_ADDRESS="")
    res = client.post("/shipping/quote", json=_quote_payload())
    assert res.status_code == 503
    assert res.json()["detail"]["code"] == "PROVIDER_CONFIGURATION_ERROR"

    state["settings"] = _ahamove_settings(AHAMOVE_SERVICE_GROUP="")
    assert client.post("/shipping/quote", json=_quote_payload()).status_code == 503


@pytest.mark.parametrize(
    "bad_body",
    [{"address": "   "}, {"lat": 0.0, "lng": 0.0}, {"lat": 10.7}, {"lat": 95.0, "lng": 106.6}],
)
def test_quote_rejects_invalid_address_and_coords(env_ctx, bad_body):
    client, _, _, _, _ = env_ctx
    assert client.post("/shipping/quote", json=_quote_payload(**bad_body)).status_code == 422


def test_quote_provider_errors_map_cleanly_without_fallback(env_ctx):
    client, state, _, _, _ = env_ctx

    def timeout_fn(req):
        raise httpx.ReadTimeout("timeout", request=req)

    state["estimate_response"] = timeout_fn
    assert client.post("/shipping/quote", json=_quote_payload()).status_code == 504

    state["estimate_response"] = httpx.Response(401, json={"code": "NOT_AUTHORIZED"})
    assert client.post("/shipping/quote", json=_quote_payload()).status_code == 502

    state["estimate_response"] = httpx.Response(200, content=b"bad-json")
    assert client.post("/shipping/quote", json=_quote_payload()).status_code == 502

    state["estimate_response"] = httpx.Response(
        200, json=[{"service_id": "SGN-BIKE", "data": {"distance": 3.0, "total_fee": 30000, "total_price": 25000}}]
    )
    assert client.post("/shipping/quote", json=_quote_payload()).status_code == 502


# ---------------------------------------------------------------------------
# FIX-02 Complete Quote Binding & FIX-03 Reservation Lifecycle Tests
# ---------------------------------------------------------------------------


def test_fix02_quote_binding_rejects_any_parameter_change(env_ctx):
    client, state, _, clock, _ = env_ctx
    q = client.post("/shipping/quote", json=_quote_payload(voucher_code="WELCOME10")).json()
    qid = q["quote_id"]

    mismatches = [
        {"customer_id": "other-cust"},
        {"customer_name": "Ten Khac"},
        {"phone": "0988888888"},
        {"address": "999 Other Street"},
        {"lat": 10.80, "lng": 106.71},
        {"payment_method": "MOCK_PREPAID"},
        {"voucher_code": None},
        {"items": [{"food_id": 1, "size_id": 2, "topping_ids": [1], "note": "It cay", "quantity": 3}]},
    ]
    for override in mismatches:
        kw = {"voucher_code": "WELCOME10", **override}
        res = client.post("/orders", json=_order_payload(qid, **kw))
        assert res.status_code == 409, f"Expected 409 for {override}, got {res.status_code}"
        assert res.json()["detail"]["code"] == "QUOTE_MISMATCH"

    # Unchanged valid checkout succeeds
    ok = client.post("/orders", json=_order_payload(qid, voucher_code="WELCOME10"))
    assert ok.status_code == 201
    dup = client.post("/orders", json=_order_payload(qid, voucher_code="WELCOME10"))
    assert dup.status_code == 409
    assert dup.json()["detail"]["code"] == "QUOTE_ALREADY_USED"


def test_fix03_reservation_survives_cleanup_eviction_and_concurrent_reserve():
    clock = _Clock(1000.0)
    store = QuoteStore(ttl_seconds=300.0, max_size=2, clock=clock)
    settings = load_settings(env={"DELIVERY_PROVIDER_MODE": "MOCK_TEST"})
    svc = ShippingQuoteService(settings, store)

    q1 = svc.create_quote(db=None, customer_id="c1", customer_name="A", phone="0901234567", address="Addr 1", lat=None, lng=None, payment_method="COD", items=None)
    q2 = svc.create_quote(db=None, customer_id="c2", customer_name="B", phone="0901234567", address="Addr 2", lat=None, lng=None, payment_method="COD", items=None)

    # Concurrent reserve on q1: only 1 thread succeeds
    barrier = threading.Barrier(2)
    results = []

    def _try_reserve():
        barrier.wait()
        try:
            store.reserve(
                quote_id=q1.quote_id, provider_mode=ProviderMode.MOCK_TEST,
                customer_id="c1", recipient_name="A", recipient_phone="0901234567",
                address="Addr 1", lat=None, lng=None, payment_method="COD",
                cart_fingerprint=q1.cart_fingerprint,
            )
            results.append("OK")
        except Exception as exc:
            results.append(exc.__class__.__name__)

    t1 = threading.Thread(target=_try_reserve)
    t2 = threading.Thread(target=_try_reserve)
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert sorted(results) == ["OK", "QuoteAlreadyUsedError"]

    # Advance clock past expiry while q1 is RESERVED: q1 survives cleanup, q2 is cleaned!
    clock.now = 1400.0
    assert store.count() == 1

    # Release expired reservation -> deletes instead of becoming ACTIVE
    store.release_reservation(q1.quote_id)
    assert store.count() == 0

    # Capacity eviction protects RESERVED entries; full RESERVED store raises QuoteCapacityError
    q3 = svc.create_quote(db=None, customer_id="c3", customer_name="C", phone="0901234567", address="Addr 3", lat=None, lng=None, payment_method="COD", items=None)
    q4 = svc.create_quote(db=None, customer_id="c4", customer_name="D", phone="0901234567", address="Addr 4", lat=None, lng=None, payment_method="COD", items=None)
    store.reserve(quote_id=q3.quote_id, provider_mode=ProviderMode.MOCK_TEST, customer_id="c3", recipient_name="C", recipient_phone="0901234567", address="Addr 3", lat=None, lng=None, payment_method="COD", cart_fingerprint=q3.cart_fingerprint)
    # Adding q5 evicts ACTIVE q4, keeps RESERVED q3
    q5 = svc.create_quote(db=None, customer_id="c5", customer_name="E", phone="0901234567", address="Addr 5", lat=None, lng=None, payment_method="COD", items=None)
    store.reserve(quote_id=q5.quote_id, provider_mode=ProviderMode.MOCK_TEST, customer_id="c5", recipient_name="E", recipient_phone="0901234567", address="Addr 5", lat=None, lng=None, payment_method="COD", cart_fingerprint=q5.cart_fingerprint)
    with pytest.raises(QuoteCapacityError):
        svc.create_quote(db=None, customer_id="c6", customer_name="F", phone="0901234567", address="Addr 6", lat=None, lng=None, payment_method="COD", items=None)


# ---------------------------------------------------------------------------
# FIX-04 Transaction Boundary, Refresh Failure & DB Uniqueness Tests
# ---------------------------------------------------------------------------


def test_fix04_commit_failure_rolls_back_and_releases_quote(env_ctx, monkeypatch):
    client, _, store, _, TestingSession = env_ctx
    q = client.post("/shipping/quote", json=_quote_payload(voucher_code="WELCOME10")).json()
    qid = q["quote_id"]

    def failing_commit(self):
        raise RuntimeError("simulated commit failure")

    monkeypatch.setattr("sqlalchemy.orm.session.Session.commit", failing_commit)
    with pytest.raises(RuntimeError, match="simulated commit failure"):
        client.post("/orders", json=_order_payload(qid, voucher_code="WELCOME10"))
    monkeypatch.undo()

    # No order created, voucher unchanged, quote released back to ACTIVE and usable!
    with TestingSession() as db:
        assert db.query(Order).count() == 0
        assert db.get(Voucher, "WELCOME10").used_count == 0
    ok = client.post("/orders", json=_order_payload(qid, voucher_code="WELCOME10"))
    assert ok.status_code == 201


def test_fix04_post_commit_refresh_failure_keeps_quote_consumed(env_ctx, monkeypatch):
    from sqlalchemy.orm import Session
    client, _, _, _, TestingSession = env_ctx
    q = client.post("/shipping/quote", json=_quote_payload(voucher_code="WELCOME10")).json()
    qid = q["quote_id"]

    orig_refresh = Session.refresh

    def failing_refresh(self, instance, *args, **kwargs):
        if isinstance(instance, Order):
            raise RuntimeError("simulated post-commit refresh failure")
        return orig_refresh(self, instance, *args, **kwargs)

    monkeypatch.setattr(Session, "refresh", failing_refresh)
    with pytest.raises(RuntimeError, match="simulated post-commit refresh failure"):
        client.post("/orders", json=_order_payload(qid, voucher_code="WELCOME10"))
    monkeypatch.undo()

    # Order IS persisted & voucher IS used; quote MUST NOT be reusable!
    with TestingSession() as db:
        assert db.query(Order).count() == 1
        assert db.get(Voucher, "WELCOME10").used_count == 1
    dup = client.post("/orders", json=_order_payload(qid, voucher_code="WELCOME10"))
    assert dup.status_code == 409
    assert dup.json()["detail"]["code"] == "QUOTE_ALREADY_USED"


def test_fix04_db_partial_unique_index_blocks_duplicate_quote_but_allows_nulls(env_ctx):
    _, _, _, _, TestingSession = env_ctx
    with TestingSession() as db:
        o1 = Order(customer_id="c1", customer_name="A", phone="0901234567", address="A", zone_id="", payment_method="COD", subtotal=10000, discount=0, shipping_fee=0, total=10000, quote_id=None)
        o2 = Order(customer_id="c2", customer_name="B", phone="0901234567", address="B", zone_id="", payment_method="COD", subtotal=10000, discount=0, shipping_fee=0, total=10000, quote_id=None)
        o3 = Order(customer_id="c3", customer_name="C", phone="0901234567", address="C", zone_id="", payment_method="COD", subtotal=10000, discount=0, shipping_fee=0, total=10000, quote_id="q_same")
        db.add_all([o1, o2, o3])
        db.commit()

        o4 = Order(customer_id="c4", customer_name="D", phone="0901234567", address="D", zone_id="", payment_method="COD", subtotal=10000, discount=0, shipping_fee=0, total=10000, quote_id="q_same")
        db.add(o4)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


# ---------------------------------------------------------------------------
# FIX-05 Explicit Mode, FIX-07 DB Isolation, FIX-08 Voucher Concurrency
# ---------------------------------------------------------------------------


def test_fix05_create_order_requires_explicit_provider_mode(env_ctx):
    _, _, _, _, TestingSession = env_ctx
    req = OrderCreate(**_order_payload(None, zone_id="near"))
    with TestingSession() as db:
        with pytest.raises(TypeError, match="provider_mode"):
            create_order(db, req)  # type: ignore[call-arg]


def test_fix07_database_isolation_rejects_real_db_in_test_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("D2C_TEST_MODE", "1")
    with monkeypatch.context() as mp:
        mp.delenv("DATABASE_URL", raising=False)
        with pytest.raises(RuntimeError, match="real d2c_food.db"):
            resolve_database_url(None)
    with pytest.raises(RuntimeError, match="real d2c_food.db"):
        resolve_database_url(database_module.DEFAULT_DATABASE_URL)

    temp_db = tmp_path / "isolated_test.db"
    url = resolve_database_url(f"sqlite:///{temp_db.as_posix()}")
    assert "isolated_test.db" in url

    # Confirm configure_database works cleanly on temp DB and can be restored to default
    old_url = database_module.DATABASE_URL
    try:
        database_module.configure_database(url)
        Base.metadata.create_all(bind=database_module.engine)
        ensure_order_shipping_columns(database_module.engine)
        assert temp_db.exists()
    finally:
        database_module.configure_database(old_url)


def test_fix08_concurrent_voucher_last_slot_and_concurrent_checkout(tmp_path):
    db_file = tmp_path / "concurrent.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Base.metadata.create_all(eng)
    LocalSession = sessionmaker(bind=eng, expire_on_commit=False)
    with LocalSession() as db:
        seed_data(db)
        v = db.get(Voucher, "WELCOME10")
        v.usage_limit = 1
        v.used_count = 0
        db.commit()

    store = QuoteStore(ttl_seconds=300.0)
    settings = load_settings(env={"DELIVERY_PROVIDER_MODE": "MOCK_TEST"})
    q_svc = ShippingQuoteService(settings, store)
    with LocalSession() as db:
        q1 = q_svc.create_quote(db=db, customer_id="c1", customer_name="A", phone="0901234567", address="Addr 1", lat=None, lng=None, payment_method="COD", items=[OrderCreate(**_order_payload(None, zone_id="near")).items[0]], voucher_code="WELCOME10", zone_id="near")
        q2 = q_svc.create_quote(db=db, customer_id="c2", customer_name="B", phone="0901234567", address="Addr 2", lat=None, lng=None, payment_method="COD", items=[OrderCreate(**_order_payload(None, zone_id="near")).items[0]], voucher_code="WELCOME10", zone_id="near")

    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def _checkout(cid: str, name: str, addr: str, q_rec):
        barrier.wait()
        req = OrderCreate(**_order_payload(q_rec.quote_id, customer_id=cid, customer_name=name, address=addr, voucher_code="WELCOME10", zone_id="near"))
        reserved = store.reserve(
            quote_id=q_rec.quote_id, provider_mode=ProviderMode.MOCK_TEST,
            customer_id=cid, recipient_name=name, recipient_phone="0901234567",
            address=addr, lat=None, lng=None, payment_method="COD",
            cart_fingerprint=q_rec.cart_fingerprint,
        )
        committed = False

        def _on_c():
            nonlocal committed
            committed = True
            store.confirm_consumed(reserved.quote_id)

        with LocalSession() as db:
            try:
                create_order(db, req, provider_mode=ProviderMode.MOCK_TEST, quote=reserved, on_committed=_on_c)
                outcomes.append("CREATED")
            except Exception as exc:
                if not committed:
                    store.release_reservation(reserved.quote_id)
                outcomes.append(exc.__class__.__name__)

    t1 = threading.Thread(target=_checkout, args=("c1", "A", "Addr 1", q1))
    t2 = threading.Thread(target=_checkout, args=("c2", "B", "Addr 2", q2))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    eng.dispose()

    assert sorted(outcomes) == ["CREATED", "HTTPException"]
    eng2 = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    with sessionmaker(bind=eng2)() as db:
        assert db.query(Order).count() == 1
        assert db.get(Voucher, "WELCOME10").used_count == 1
    eng2.dispose()


def test_sqlite_legacy_migration_preserves_existing_orders_without_fake_data():
    temp_engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    with temp_engine.connect() as conn:
        conn.exec_driver_sql(
            """
            CREATE TABLE orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id VARCHAR(60),
                customer_name VARCHAR(120),
                phone VARCHAR(20),
                address TEXT,
                zone_id VARCHAR(20),
                payment_method VARCHAR(20),
                status VARCHAR(30),
                rejection_reason TEXT,
                subtotal INTEGER,
                discount INTEGER,
                shipping_fee INTEGER,
                total INTEGER,
                voucher_code VARCHAR(32),
                created_at DATETIME,
                updated_at DATETIME
            )
            """
        )
        conn.exec_driver_sql(
            "INSERT INTO orders (customer_id, customer_name, phone, address, zone_id, payment_method, status, subtotal, discount, shipping_fee, total) "
            "VALUES ('legacy-1', 'Legacy User', '0901234567', '123 Legacy', 'near', 'COD', 'DELIVERED', 50000, 0, 15000, 65000)"
        )
        conn.commit()

    ensure_order_shipping_columns(temp_engine)
    ensure_order_shipping_columns(temp_engine)

    with temp_engine.connect() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(orders)").fetchall()}
        assert {
            "shipping_provider",
            "quote_id",
            "shipping_service_id",
            "cod_amount_snapshot",
            "provider_payment_method_snapshot",
            "item_value_snapshot",
        }.issubset(cols)
        idx_list = [row[1] for row in conn.exec_driver_sql("PRAGMA index_list(orders)").fetchall()]
        assert "uq_orders_quote_id_not_null" in idx_list
        row = conn.execute(
            text(
                "SELECT customer_id, shipping_provider, quote_id, "
                "provider_payment_method_snapshot, item_value_snapshot "
                "FROM orders WHERE id = 1"
            )
        ).fetchone()
        assert row[0] == "legacy-1"
        assert row[1] is None
        assert row[2] is None
        assert row[3] is None
        assert row[4] is None
    temp_engine.dispose()


# ---------------------------------------------------------------------------
# P03-B-FIX-02: Price Binding & COD Consistency Tests
# ---------------------------------------------------------------------------


def test_fix01_quote_price_binding_rejects_food_size_topping_and_voucher_mutation(env_ctx):
    from app.models import Food, FoodSize, FoodTopping
    from datetime import timedelta

    client, _, store, _, TestingSession = env_ctx

    # 1. Food base_price changed after quote (reproduces V08 scenario)
    q1 = client.post("/shipping/quote", json=_quote_payload(voucher_code="WELCOME10")).json()
    qid1 = q1["quote_id"]
    with TestingSession() as db:
        food = db.get(Food, 1)
        orig_base = food.base_price
        food.base_price = orig_base + 15000
        db.commit()

    res1 = client.post("/orders", json=_order_payload(qid1, voucher_code="WELCOME10"))
    assert res1.status_code == 409
    assert res1.json()["detail"]["code"] == "QUOTE_PRICE_CHANGED"
    with TestingSession() as db:
        assert db.query(Order).count() == 0
        assert db.get(Voucher, "WELCOME10").used_count == 0
        # Restore food price for next subcase
        db.get(Food, 1).base_price = orig_base
        db.commit()

    # Reservation was cleanly released (not stuck in RESERVED)
    assert store._quotes[qid1].state == "ACTIVE"

    # Re-quoting after price change succeeds at checkout
    with TestingSession() as db:
        db.get(Food, 1).base_price = orig_base + 15000
        db.commit()
    q_requote = client.post("/shipping/quote", json=_quote_payload(voucher_code="WELCOME10")).json()
    ok_requote = client.post("/orders", json=_order_payload(q_requote["quote_id"], voucher_code="WELCOME10"))
    assert ok_requote.status_code == 201
    assert ok_requote.json()["total"] == q_requote["total"]
    with TestingSession() as db:
        db.query(Order).delete()
        db.get(Voucher, "WELCOME10").used_count = 0
        db.get(Food, 1).base_price = orig_base
        db.commit()

    # 2. FoodSize extra_price changed after quote
    q2 = client.post("/shipping/quote", json=_quote_payload()).json()
    with TestingSession() as db:
        sz = db.get(FoodSize, 2)
        orig_extra = sz.extra_price
        sz.extra_price = orig_extra + 5000
        db.commit()
    res2 = client.post("/orders", json=_order_payload(q2["quote_id"]))
    assert res2.status_code == 409
    assert res2.json()["detail"]["code"] == "QUOTE_PRICE_CHANGED"
    with TestingSession() as db:
        db.get(FoodSize, 2).extra_price = orig_extra
        db.commit()

    # 3. FoodTopping price changed after quote
    q3 = client.post("/shipping/quote", json=_quote_payload()).json()
    with TestingSession() as db:
        tp = db.get(FoodTopping, 1)
        orig_tp = tp.price
        tp.price = orig_tp + 3000
        db.commit()
    res3 = client.post("/orders", json=_order_payload(q3["quote_id"]))
    assert res3.status_code == 409
    assert res3.json()["detail"]["code"] == "QUOTE_PRICE_CHANGED"
    with TestingSession() as db:
        db.get(FoodTopping, 1).price = orig_tp
        db.commit()

    # 4. Voucher value changed after quote
    q4 = client.post("/shipping/quote", json=_quote_payload(voucher_code="WELCOME10")).json()
    with TestingSession() as db:
        v = db.get(Voucher, "WELCOME10")
        orig_val = v.value
        v.value = 50
        db.commit()
    res4 = client.post("/orders", json=_order_payload(q4["quote_id"], voucher_code="WELCOME10"))
    assert res4.status_code == 409
    assert res4.json()["detail"]["code"] == "QUOTE_PRICE_CHANGED"
    with TestingSession() as db:
        v = db.get(Voucher, "WELCOME10")
        v.value = orig_val
        assert v.used_count == 0
        assert db.query(Order).count() == 0
        db.commit()

    # 5. Voucher expired or exhausted after quote is rejected consistently without order creation
    q5 = client.post("/shipping/quote", json=_quote_payload(voucher_code="WELCOME10")).json()
    with TestingSession() as db:
        v = db.get(Voucher, "WELCOME10")
        orig_exp = v.expires_at
        v.expires_at = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(days=1)
        db.commit()
    res5 = client.post("/orders", json=_order_payload(q5["quote_id"], voucher_code="WELCOME10"))
    assert res5.status_code == 422
    with TestingSession() as db:
        v = db.get(Voucher, "WELCOME10")
        v.expires_at = orig_exp
        v.used_count = v.usage_limit
        db.commit()
    res6 = client.post("/orders", json=_order_payload(q5["quote_id"], voucher_code="WELCOME10"))
    assert res6.status_code == 422
    with TestingSession() as db:
        assert db.query(Order).count() == 0


def test_fix02_cod_policy_and_order_snapshots_consistency(env_ctx):
    client, state, _, _, TestingSession = env_ctx

    # COD order: CASH_BY_RECIPIENT, cod = net_goods_value, customer_total = net_goods_value + shipping_fee
    q_cod = client.post("/shipping/quote", json=_quote_payload(voucher_code="WELCOME10", payment_method="COD"))
    assert q_cod.status_code == 200
    q_cod_body = q_cod.json()
    assert q_cod_body["provider_payment_method"] == "CASH_BY_RECIPIENT"
    assert q_cod_body["cod_amount"] == 126000
    assert q_cod_body["total"] == 159000

    o_cod = client.post("/orders", json=_order_payload(q_cod_body["quote_id"], voucher_code="WELCOME10", payment_method="COD"))
    assert o_cod.status_code == 201
    o_cod_body = o_cod.json()
    assert o_cod_body["total"] == 159000
    assert o_cod_body["cod_amount_snapshot"] == 126000
    assert o_cod_body["provider_payment_method_snapshot"] == "CASH_BY_RECIPIENT"
    assert o_cod_body["item_value_snapshot"] == 126000

    with TestingSession() as db:
        db_order = db.get(Order, o_cod_body["id"])
        assert db_order.cod_amount_snapshot == 126000
        assert db_order.provider_payment_method_snapshot == "CASH_BY_RECIPIENT"
        assert db_order.item_value_snapshot == 126000

    # MOCK_PREPAID order: CASH, cod = 0, customer_total = net_goods_value + shipping_fee
    q_pre = client.post("/shipping/quote", json=_quote_payload(payment_method="MOCK_PREPAID"))
    assert q_pre.status_code == 200
    q_pre_body = q_pre.json()
    assert q_pre_body["provider_payment_method"] == "CASH"
    assert q_pre_body["cod_amount"] == 0
    assert q_pre_body["total"] == 173000

    o_pre = client.post("/orders", json=_order_payload(q_pre_body["quote_id"], payment_method="MOCK_PREPAID"))
    assert o_pre.status_code == 201
    o_pre_body = o_pre.json()
    assert o_pre_body["total"] == 173000
    assert o_pre_body["cod_amount_snapshot"] == 0
    assert o_pre_body["provider_payment_method_snapshot"] == "CASH"
    assert o_pre_body["item_value_snapshot"] == 140000


def test_fix02_cash_by_recipient_provider_rejection_has_no_fallback(env_ctx):
    client, state, _, _, _ = env_ctx
    state["estimate_response"] = httpx.Response(400, json={"code": "INVALID_PAYMENT_METHOD", "message": "Unsupported"})
    res = client.post("/shipping/quote", json=_quote_payload(payment_method="COD"))
    assert res.status_code == 502
    assert len(state["estimate_payloads"]) == 1
    assert state["estimate_payloads"][0]["payment_method"] == "CASH_BY_RECIPIENT"
