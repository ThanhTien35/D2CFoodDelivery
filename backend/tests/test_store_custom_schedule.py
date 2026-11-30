from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.main import app
from app.models import Order
from app.seed import seed_data
from app.store_models import StoreSettings
from app.store_routes import TZ, ensure_custom_hours_column, evaluate, sync_expired_busy


def _make_isolated_client(tmp_path: Path):
    db_path = tmp_path / "store_custom.db"
    eng = create_engine(f"sqlite:///{db_path.as_posix()}", connect_args={"check_same_thread": False})
    SF = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=eng)
    ensure_custom_hours_column(eng)
    with SF() as db:
        seed_data(db)

    def _override_db():
        with SF() as db:
            yield db

    app.dependency_overrides[get_db] = _override_db
    return eng, SF, TestClient(app)


def test_s01_to_s03_fresh_and_additive_idempotent_migration(tmp_path: Path):
    legacy_db = tmp_path / "legacy_store.db"
    eng = create_engine(f"sqlite:///{legacy_db.as_posix()}", connect_args={"check_same_thread": False})
    with eng.connect() as conn:
        conn.exec_driver_sql(
            "CREATE TABLE store_settings (id INTEGER PRIMARY KEY, status VARCHAR(10), busy_until VARCHAR(40), weekly_hours JSON, closed_dates JSON)"
        )
        conn.exec_driver_sql(
            """INSERT INTO store_settings VALUES (1, 'OPEN', NULL, '{"0":{"open":"08:00","close":"22:00"}}', '["2026-12-25"]')"""
        )
        conn.commit()

    ensure_custom_hours_column(eng)
    ensure_custom_hours_column(eng)

    SF = sessionmaker(bind=eng, autoflush=False, expire_on_commit=False)
    with SF() as db:
        st = db.get(StoreSettings, 1)
        assert st.status == "OPEN"
        assert st.closed_dates == ["2026-12-25"]
        assert st.custom_hours == {}


def test_s04_to_s17_validation_precedence_and_persistence(tmp_path: Path):
    eng, SF, client = _make_isolated_client(tmp_path)
    try:
        # Weekly: Mon-Sat 08:00-22:00, Sun (6) closed
        weekly = {str(i): (None if i == 6 else {"open": "08:00", "close": "22:00"}) for i in range(7)}
        r = client.put("/merchant/store/settings", json={"status": "OPEN", "weekly_hours": weekly})
        assert r.status_code == 200

        # S07-S09: invalid date, invalid time, invalid interval
        assert client.put("/merchant/store/custom-hours", json={"date": "2026-02-30", "open": "09:00", "close": "18:00"}).status_code == 422
        assert client.put("/merchant/store/custom-hours", json={"date": "2026-12-31", "open": "25:00", "close": "18:00"}).status_code == 422
        assert client.put("/merchant/store/custom-hours", json={"date": "2026-12-31", "open": "20:00", "close": "10:00"}).status_code == 422

        # S06 & S17: valid custom dates + persistence across new session
        r1 = client.put("/merchant/store/custom-hours", json={"date": "2026-12-31", "open": "10:00", "close": "20:00"})
        assert r1.status_code == 200
        assert r1.json()["custom_hours"]["2026-12-31"] == {"open": "10:00", "close": "20:00"}

        # Special opening on normally closed Sunday 2027-01-03
        r2 = client.put("/merchant/store/custom-hours", json={"date": "2027-01-03", "open": "09:00", "close": "18:00"})
        assert r2.status_code == 200

        with SF() as db:
            st = db.get(StoreSettings, 1)
            # S10: 2026-12-31 09:00 outside custom 10:00-20:00, 12:00 inside
            assert evaluate(st, datetime(2026, 12, 31, 9, 0, tzinfo=TZ)).is_accepting_orders is False
            assert evaluate(st, datetime(2026, 12, 31, 12, 0, tzinfo=TZ)).is_accepting_orders is True
            # S11: Sunday 2027-01-03 12:00 open due to custom_hours
            assert evaluate(st, datetime(2027, 1, 3, 12, 0, tzinfo=TZ)).is_accepting_orders is True

            # S12: Manual CLOSED overrides custom_hours
            st.status = "CLOSED"
            assert evaluate(st, datetime(2026, 12, 31, 12, 0, tzinfo=TZ)).is_accepting_orders is False

            # S13 & S14: Active BUSY overrides custom_hours; expired BUSY falls back to custom_hours
            st.status = "BUSY"
            st.busy_until = datetime(2026, 12, 31, 12, 30, tzinfo=TZ).isoformat()
            assert evaluate(st, datetime(2026, 12, 31, 12, 0, tzinfo=TZ)).is_accepting_orders is False
            assert evaluate(st, datetime(2026, 12, 31, 12, 35, tzinfo=TZ)).is_accepting_orders is True
            assert sync_expired_busy(st, datetime(2026, 12, 31, 12, 35, tzinfo=TZ)) is True

            # S15: closed_dates takes precedence over custom_hours
            st.status = "OPEN"
            st.closed_dates = ["2026-12-31"]
            assert evaluate(st, datetime(2026, 12, 31, 12, 0, tzinfo=TZ)).is_accepting_orders is False

        # S16: Removing custom override restores Sunday closed weekly schedule
        r_del = client.delete("/merchant/store/custom-hours/2027-01-03")
        assert r_del.status_code == 200
        assert "2027-01-03" not in r_del.json()["custom_hours"]
        with SF() as db:
            st = db.get(StoreSettings, 1)
            assert evaluate(st, datetime(2027, 1, 3, 12, 0, tzinfo=TZ)).is_accepting_orders is False
    finally:
        app.dependency_overrides.clear()


def test_s18_to_s20_backend_checkout_enforcement_and_snapshots(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("DELIVERY_PROVIDER_MODE", "MOCK_TEST")
    monkeypatch.setenv("NOTIFICATION_PROVIDER_MODE", "MOCK_TEST")
    eng, SF, client = _make_isolated_client(tmp_path)
    try:
        weekly = {str(i): {"open": "08:00", "close": "22:00"} for i in range(7)}
        client.put("/merchant/store/settings", json={"status": "OPEN", "weekly_hours": weekly})
        client.put("/merchant/store/custom-hours", json={"date": "2026-12-31", "open": "10:00", "close": "20:00"})

        q = client.post("/shipping/quote", json={
            "customer_id": "s18-cust",
            "customer_name": "Tester",
            "phone": "0901234567",
            "address": "227 Nguyen Van Cu",
            "payment_method": "COD",
            "items": [{"food_id": 1, "size_id": 1, "topping_ids": [], "note": "", "quantity": 1}],
            "zone_id": "near",
        })
        assert q.status_code == 200
        qid = q.json()["quote_id"]

        class _FixedDt(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 31, 9, 30, tzinfo=TZ)

        # S19: Outside custom hours (09:30 < 10:00) -> 409
        with patch("app.main.datetime", _FixedDt):
            r_out = client.post("/orders", json={
                "customer_id": "s18-cust",
                "customer_name": "Tester",
                "phone": "0901234567",
                "address": "227 Nguyen Van Cu",
                "zone_id": "near",
                "quote_id": qid,
                "payment_method": "COD",
                "voucher_code": None,
                "items": [{"food_id": 1, "size_id": 1, "topping_ids": [], "note": "", "quantity": 1}],
            })
        assert r_out.status_code == 409

        # S18: Inside custom hours (12:00) -> 201
        class _InsideDt(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 31, 12, 0, tzinfo=TZ)

        with patch("app.main.datetime", _InsideDt):
            r_in = client.post("/orders", json={
                "customer_id": "s18-cust",
                "customer_name": "Tester",
                "phone": "0901234567",
                "address": "227 Nguyen Van Cu",
                "zone_id": "near",
                "quote_id": qid,
                "payment_method": "COD",
                "voucher_code": None,
                "items": [{"food_id": 1, "size_id": 1, "topping_ids": [], "note": "", "quantity": 1}],
            })
        assert r_in.status_code in (200, 201), r_in.text
        oid = r_in.json()["id"]
        orig_total = r_in.json()["total"]

        # S20: Removing custom schedule does not alter historical Order snapshot
        client.delete("/merchant/store/custom-hours/2026-12-31")
        with SF() as db:
            assert db.get(Order, oid).total == orig_total
    finally:
        app.dependency_overrides.clear()
