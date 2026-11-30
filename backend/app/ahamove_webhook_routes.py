"""Authenticated AhaMove Staging webhook receiver & durable sync coalescing."""
from __future__ import annotations

import hmac
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .config import AhaMoveConfigError, ProviderMode, Settings
from .database import get_db
from .delivery_models import Shipment
from .delivery_routes import get_delivery_settings
from .models import utc_now

router = APIRouter(tags=["AhaMove Webhooks"])

MAX_WEBHOOK_BODY_BYTES = 65_536


def _verify_webhook_auth(request: Request, settings: Settings) -> None:
    if not settings.webhook_enabled:
        raise HTTPException(503, detail={"code": "WEBHOOK_DISABLED", "message": "Webhook chưa được bật"})
    if settings.provider_mode != ProviderMode.AHAMOVE_STAGING:
        raise HTTPException(
            403,
            detail={"code": "WEBHOOK_ENVIRONMENT_NOT_SUPPORTED", "message": "Webhook chỉ hỗ trợ AHAMOVE_STAGING"},
        )
    try:
        settings.validate_webhook_config()
    except AhaMoveConfigError:
        raise HTTPException(
            503,
            detail={"code": "WEBHOOK_MISCONFIGURED", "message": "Cấu hình webhook chưa hợp lệ"},
        ) from None

    expected_secret = (settings.webhook_secret or "").strip()
    if settings.webhook_auth_mode == "BEARER_TOKEN":
        auth_header = request.headers.get("authorization")
        if not auth_header:
            raise HTTPException(401, detail={"code": "WEBHOOK_UNAUTHORIZED", "message": "Thiếu xác thực webhook"})
        parts = auth_header.split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            raise HTTPException(401, detail={"code": "WEBHOOK_UNAUTHORIZED", "message": "Header xác thực không hợp lệ"})
        provided = parts[1].strip()
    elif settings.webhook_auth_mode == "API_KEY":
        provided = (request.headers.get("apikey") or "").strip()
        if not provided:
            raise HTTPException(401, detail={"code": "WEBHOOK_UNAUTHORIZED", "message": "Thiếu API key webhook"})
    else:
        raise HTTPException(503, detail={"code": "WEBHOOK_MISCONFIGURED", "message": "Chế độ xác thực không hỗ trợ"})

    if not hmac.compare_digest(provided.encode("utf-8"), expected_secret.encode("utf-8")):
        raise HTTPException(401, detail={"code": "WEBHOOK_UNAUTHORIZED", "message": "Xác thực webhook thất bại"})


@router.post("/webhooks/ahamove/staging", status_code=202)
async def receive_ahamove_staging_webhook(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_delivery_settings),
) -> dict[str, Any]:
    _verify_webhook_auth(request, settings)

    raw_body = await request.body()
    if len(raw_body) > MAX_WEBHOOK_BODY_BYTES:
        raise HTTPException(413, detail={"code": "PAYLOAD_TOO_LARGE", "message": "Payload webhook vượt giới hạn"})

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise HTTPException(400, detail={"code": "INVALID_WEBHOOK_PAYLOAD", "message": "Payload webhook không phải JSON hợp lệ"}) from None

    if not isinstance(payload, dict):
        raise HTTPException(400, detail={"code": "INVALID_WEBHOOK_PAYLOAD", "message": "Payload webhook phải là JSON object"})

    raw_id = payload.get("_id") or payload.get("order_id")
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise HTTPException(400, detail={"code": "MISSING_PROVIDER_ORDER_ID", "message": "Thiếu mã vận đơn đối tác"})
    prov_id = raw_id.strip()

    # Exact lookup only: never strip '-' suffix blindly or fabricate/guess internal orders
    shipment = db.scalar(
        select(Shipment).where(
            Shipment.provider_order_id == prov_id,
            Shipment.provider == "AhaMove",
            Shipment.provider_environment == ProviderMode.AHAMOVE_STAGING.value,
        )
    )
    if shipment is None:
        return {
            "status": "ignored",
            "queued": False,
            "reason": "UNKNOWN_OR_STOP_LEVEL_PROVIDER_ORDER",
        }

    now = utc_now()
    db.execute(
        update(Shipment)
        .where(Shipment.id == shipment.id)
        .values(
            sync_pending=True,
            sync_requested_generation=Shipment.sync_requested_generation + 1,
            sync_requested_at=now,
            next_sync_at=now,
            updated_at=now,
        )
    )
    db.commit()
    return {
        "status": "accepted",
        "queued": True,
        "provider_order_id": prov_id,
        "order_id": shipment.order_id,
    }
