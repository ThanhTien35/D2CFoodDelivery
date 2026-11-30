"""FastAPI routes for FCM device registration and unregister within the demo trust boundary."""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .config import NotificationSettings, load_notification_settings
from .database import get_db
from .notification_schemas import DeviceRegisterIn, DeviceRegisterOut, DeviceUnregisterIn, DeviceUnregisterOut
from .notification_service import register_device, unregister_device

router = APIRouter(prefix="/notifications/devices", tags=["notifications"])
_DEFAULT_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"


def get_notification_settings() -> NotificationSettings:
    return load_notification_settings(env_file=_DEFAULT_ENV_FILE)


@router.post("/register", response_model=DeviceRegisterOut)
def register_notification_device(
    payload: DeviceRegisterIn,
    db: Session = Depends(get_db),
    settings: NotificationSettings = Depends(get_notification_settings),
):
    return register_device(db, payload, settings)


@router.post("/unregister", response_model=DeviceUnregisterOut)
def unregister_notification_device(
    payload: DeviceUnregisterIn,
    db: Session = Depends(get_db),
    settings: NotificationSettings = Depends(get_notification_settings),
):
    return unregister_device(db, payload, settings)
