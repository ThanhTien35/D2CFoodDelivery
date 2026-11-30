"""Registration API and device binding tests (R01-R10)."""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.config import NotificationProviderMode, NotificationSettings
from app.database import Base, get_db
from app.main import app, ensure_notification_tables_and_columns
from app.notification_models import NotificationDevice
from app.notification_routes import get_notification_settings


def _setup_client(tmp_path: Path, *, demo_enabled: bool = True):
    db_file = tmp_path / "notif_reg.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    Session = sessionmaker(bind=eng, autoflush=False, autocommit=False)
    Base.metadata.create_all(bind=eng)
    ensure_notification_tables_and_columns(eng)

    def _override_db():
        with Session() as db:
            yield db

    settings = NotificationSettings(
        mode=NotificationProviderMode.MOCK_TEST,
        demo_registration_enabled=demo_enabled,
    )
    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_notification_settings] = lambda: settings
    return Session, eng


def test_r01_to_r09_registration_rotation_multidevice_switch_and_unregister(tmp_path: Path, caplog):
    Session, eng = _setup_client(tmp_path, demo_enabled=True)
    tok1 = "fcm_synthetic_token_device1_v1"
    tok2 = "fcm_synthetic_token_device1_v2"
    tok3 = "fcm_synthetic_token_device2_v1"

    try:
        with caplog.at_level(logging.INFO), TestClient(app) as client:
            # R01: Valid registration
            r1 = client.post(
                "/notifications/devices/register",
                json={
                    "installation_id": "inst-1",
                    "registration_token": tok1,
                    "principal_id": "customer-demo",
                    "principal_role": "CUSTOMER",
                    "binding_version": 1,
                },
            )
            assert r1.status_code == 200
            d1 = r1.json()
            assert d1["active"] is True
            assert d1["binding_version"] == 1
            assert tok1 not in r1.text  # R09: no token echo

            # R02: Repeated registration is idempotent
            r2 = client.post(
                "/notifications/devices/register",
                json={
                    "installation_id": "inst-1",
                    "registration_token": tok1,
                    "principal_id": "customer-demo",
                    "principal_role": "CUSTOMER",
                    "binding_version": 1,
                },
            )
            assert r2.status_code == 200
            assert r2.json()["registration_id"] == d1["registration_id"]
            assert r2.json()["binding_version"] == 1

            # R03: Token rotation on inst-1 deactivates tok1 and activates tok2 with binding_version=2
            r3 = client.post(
                "/notifications/devices/register",
                json={
                    "installation_id": "inst-1",
                    "registration_token": tok2,
                    "principal_id": "customer-demo",
                    "principal_role": "CUSTOMER",
                    "binding_version": 2,
                },
            )
            assert r3.status_code == 200
            assert r3.json()["binding_version"] == 2

            # R04: Second device for same customer stays active alongside inst-1
            r4 = client.post(
                "/notifications/devices/register",
                json={
                    "installation_id": "inst-2",
                    "registration_token": tok3,
                    "principal_id": "customer-demo",
                    "principal_role": "CUSTOMER",
                    "binding_version": 1,
                },
            )
            assert r4.status_code == 200
            assert r4.json()["active"] is True

            with Session() as db:
                active_devs = db.scalars(
                    select(NotificationDevice).where(
                        NotificationDevice.principal_id == "customer-demo",
                        NotificationDevice.active.is_(True),
                    )
                ).all()
                assert len(active_devs) == 2

            # R06: inst-1 switches principal to merchant-demo -> deactivates customer binding on inst-1
            r6 = client.post(
                "/notifications/devices/register",
                json={
                    "installation_id": "inst-1",
                    "registration_token": tok2,
                    "principal_id": "merchant-demo",
                    "principal_role": "MERCHANT",
                    "binding_version": 3,
                },
            )
            assert r6.status_code == 200
            assert r6.json()["principal_role"] == "MERCHANT"
            assert r6.json()["binding_version"] == 3

            # R07: Obsolete unregister with binding_version=2 must NOT deactivate binding_version=3
            r7 = client.post(
                "/notifications/devices/unregister",
                json={"installation_id": "inst-1", "binding_version": 2},
            )
            assert r7.status_code == 200
            assert r7.json()["deactivated_count"] == 0
            assert r7.json()["active"] is True

            # R05: Logout unregister with current binding_version=3 deactivates inst-1, leaves inst-2 active
            r5 = client.post(
                "/notifications/devices/unregister",
                json={"installation_id": "inst-1", "binding_version": 3},
            )
            assert r5.status_code == 200
            assert r5.json()["deactivated_count"] == 1
            assert r5.json()["active"] is False

            # Repeated unregister is idempotent
            r5_dup = client.post(
                "/notifications/devices/unregister",
                json={"installation_id": "inst-1"},
            )
            assert r5_dup.status_code == 200
            assert r5_dup.json()["deactivated_count"] == 0

            # R08: Malformed input rejected
            r8 = client.post(
                "/notifications/devices/register",
                json={
                    "installation_id": "inst-1",
                    "registration_token": "short",
                    "principal_id": "customer-demo",
                    "principal_role": "ADMIN",
                },
            )
            assert r8.status_code == 422

        # R09: Raw tokens never logged
        for rec in caplog.records:
            assert tok1 not in rec.getMessage()
            assert tok2 not in rec.getMessage()
            assert tok3 not in rec.getMessage()
    finally:
        app.dependency_overrides.clear()
        eng.dispose()


def test_r10_demo_registration_trust_boundary_enforced(tmp_path: Path):
    (tmp_path / "dis").mkdir(exist_ok=True)
    _, eng_disabled = _setup_client(tmp_path / "dis", demo_enabled=False)
    try:
        with TestClient(app) as client:
            r = client.post(
                "/notifications/devices/register",
                json={
                    "installation_id": "inst-1",
                    "registration_token": "fcm_synthetic_token_long_1234",
                    "principal_id": "customer-demo",
                    "principal_role": "CUSTOMER",
                    "binding_version": 1,
                },
            )
            assert r.status_code == 403
            assert r.json()["detail"]["code"] == "DEMO_REGISTRATION_DISABLED"
    finally:
        app.dependency_overrides.clear()
        eng_disabled.dispose()

    (tmp_path / "en").mkdir(exist_ok=True)
    _, eng_en = _setup_client(tmp_path / "en", demo_enabled=True)
    try:
        with TestClient(app) as client:
            r_bad_merch = client.post(
                "/notifications/devices/register",
                json={
                    "installation_id": "inst-1",
                    "registration_token": "fcm_synthetic_token_long_1234",
                    "principal_id": "evil-other-merchant",
                    "principal_role": "MERCHANT",
                    "binding_version": 1,
                },
            )
            assert r_bad_merch.status_code == 403
            assert r_bad_merch.json()["detail"]["code"] == "UNAUTHORIZED_MERCHANT_PRINCIPAL"
    finally:
        app.dependency_overrides.clear()
        eng_en.dispose()
