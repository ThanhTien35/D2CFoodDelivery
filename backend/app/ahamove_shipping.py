"""AhaMove v3 Shipping Estimation request builder, validator, and response parser.

Does NOT integrate with Checkout, Orders, or Android yet (P03-A scope only).
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Any, Literal

from .ahamove_client import AhaMoveClient, AhaMoveInvalidResponseError
from .config import ProviderMode, Settings

_MOBILE_RE = re.compile(r"^(0[0-9]{9}|84[0-9]{9})$")
_SERVICE_TOKEN_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]*$")
AhaMovePaymentMethod = Literal["CASH", "BALANCE", "CASH_BY_RECIPIENT"]
_ALLOWED_PAYMENT_METHODS: frozenset[str] = frozenset({"CASH", "BALANCE", "CASH_BY_RECIPIENT"})


class AhaMoveShippingValidationError(ValueError):
    """Raised when shipping estimate input parameters fail validation."""


def _validate_non_empty_text(value: str, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise AhaMoveShippingValidationError(f"{field_name} must not be empty")
    return value.strip()


def _validate_mobile(value: str, field_name: str) -> str:
    cleaned = _validate_non_empty_text(value, field_name)
    if not _MOBILE_RE.match(cleaned):
        raise AhaMoveShippingValidationError(
            f"{field_name} must be a valid Vietnam phone number (0xxxxxxxxx or 84xxxxxxxxx)"
        )
    return cleaned


def _validate_coords(lat: float | None, lng: float | None, label: str) -> tuple[float | None, float | None]:
    if (lat is None) != (lng is None):
        raise AhaMoveShippingValidationError(
            f"{label}: lat and lng must both be provided or both omitted"
        )
    if lat is None and lng is None:
        return None, None
    assert lat is not None and lng is not None
    if isinstance(lat, bool) or isinstance(lng, bool):
        raise AhaMoveShippingValidationError(f"{label}: coordinates must be numeric")
    lat_f = float(lat)
    lng_f = float(lng)
    if not math.isfinite(lat_f) or not math.isfinite(lng_f):
        raise AhaMoveShippingValidationError(f"{label}: coordinates must be finite")
    if lat_f < -90.0 or lat_f > 90.0:
        raise AhaMoveShippingValidationError(f"{label}: lat must be between -90 and 90")
    if lng_f < -180.0 or lng_f > 180.0:
        raise AhaMoveShippingValidationError(f"{label}: lng must be between -180 and 180")
    return lat_f, lng_f


def _parse_non_negative_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AhaMoveInvalidResponseError(f"Estimate response '{field_name}' must be numeric")
    val_f = float(value)
    if not math.isfinite(val_f) or val_f < 0:
        raise AhaMoveInvalidResponseError(
            f"Estimate response '{field_name}' must be a non-negative finite number"
        )
    if val_f != int(val_f):
        raise AhaMoveInvalidResponseError(
            f"Estimate response '{field_name}' (VND) must be a whole integer"
        )
    return int(val_f)


def _parse_non_negative_float(value: Any, field_name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise AhaMoveInvalidResponseError(f"Estimate response '{field_name}' must be numeric")
    val_f = float(value)
    if not math.isfinite(val_f) or val_f < 0:
        raise AhaMoveInvalidResponseError(
            f"Estimate response '{field_name}' must be a non-negative finite number"
        )
    return val_f


@dataclass(frozen=True)
class DeliveryPoint:
    address: str
    name: str
    mobile: str
    lat: float | None = None
    lng: float | None = None
    short_address: str | None = None
    remarks: str | None = None

    def __post_init__(self) -> None:
        addr = _validate_non_empty_text(self.address, "address")
        nm = _validate_non_empty_text(self.name, "name")
        mob = _validate_mobile(self.mobile, "mobile")
        lat_v, lng_v = _validate_coords(self.lat, self.lng, "DeliveryPoint")
        object.__setattr__(self, "address", addr)
        object.__setattr__(self, "name", nm)
        object.__setattr__(self, "mobile", mob)
        object.__setattr__(self, "lat", lat_v)
        object.__setattr__(self, "lng", lng_v)
        if self.short_address is not None:
            cleaned = self.short_address.strip()
            object.__setattr__(self, "short_address", cleaned or None)
        if self.remarks is not None:
            cleaned = self.remarks.strip()
            object.__setattr__(self, "remarks", cleaned or None)

    def to_path_dict(self) -> dict[str, Any]:
        point: dict[str, Any] = {
            "address": self.address,
            "name": self.name,
            "mobile": self.mobile,
        }
        if self.lat is not None and self.lng is not None:
            point["lat"] = self.lat
            point["lng"] = self.lng
        if self.short_address:
            point["short_address"] = self.short_address
        if self.remarks:
            point["remarks"] = self.remarks
        return point


@dataclass(frozen=True)
class ShippingEstimateRequest:
    pickup: DeliveryPoint
    dropoff: DeliveryPoint
    service_group: str | None = None
    service_id: str | None = None
    payment_method: AhaMovePaymentMethod = "CASH"
    cod_amount: int | None = None
    item_value: int | None = None
    order_time: int = 0

    def __post_init__(self) -> None:
        if bool(self.service_group) == bool(self.service_id):
            raise AhaMoveShippingValidationError(
                "Exactly one of service_group or service_id must be provided"
            )
        if self.service_group is not None:
            sg = _validate_non_empty_text(self.service_group, "service_group").upper()
            if not _SERVICE_TOKEN_RE.match(sg):
                raise AhaMoveShippingValidationError("Invalid service_group format")
            object.__setattr__(self, "service_group", sg)
        if self.service_id is not None:
            sid = _validate_non_empty_text(self.service_id, "service_id").upper()
            if not _SERVICE_TOKEN_RE.match(sid):
                raise AhaMoveShippingValidationError("Invalid service_id format")
            object.__setattr__(self, "service_id", sid)
        if not isinstance(self.payment_method, str) or self.payment_method not in _ALLOWED_PAYMENT_METHODS:
            raise AhaMoveShippingValidationError(
                f"payment_method must be one of {sorted(_ALLOWED_PAYMENT_METHODS)}"
            )
        if self.cod_amount is not None:
            if isinstance(self.cod_amount, bool) or self.cod_amount < 0:
                raise AhaMoveShippingValidationError("cod_amount must be >= 0")
        if self.item_value is not None:
            if isinstance(self.item_value, bool) or self.item_value < 0:
                raise AhaMoveShippingValidationError("item_value must be >= 0")
        if isinstance(self.order_time, bool) or self.order_time < 0:
            raise AhaMoveShippingValidationError("order_time must be >= 0")

    def to_ahamove_payload(self) -> dict[str, Any]:
        dropoff_dict = self.dropoff.to_path_dict()
        if self.cod_amount is not None and self.cod_amount > 0:
            dropoff_dict["cod"] = self.cod_amount
        if self.item_value is not None and self.item_value > 0:
            dropoff_dict["item_value"] = self.item_value

        payload: dict[str, Any] = {
            "order_time": self.order_time,
            "path": [
                self.pickup.to_path_dict(),
                dropoff_dict,
            ],
            "payment_method": self.payment_method,
        }
        if self.service_id is not None:
            payload["services"] = [{"_id": self.service_id, "requests": []}]
        elif self.service_group is not None:
            payload["group_services"] = [{"_id": self.service_group, "group_requests": []}]
        return payload


@dataclass(frozen=True)
class ShippingEstimateResult:
    provider: str
    environment: ProviderMode
    service_id: str
    distance_km: float
    duration_seconds: int | None
    total_fee: int
    total_price: int | None
    shipping_fee_vnd: int
    fee_source_field: str


class AhaMoveShippingService:
    """Service for requesting and validating shipping fee estimates from AhaMove v3."""

    def __init__(self, client: AhaMoveClient, settings: Settings) -> None:
        self._client = client
        self._settings = settings

    def estimate(self, request: ShippingEstimateRequest) -> ShippingEstimateResult:
        payload = request.to_ahamove_payload()
        raw_response = self._client.estimate_order(payload)
        return self._parse_and_select(raw_response, request)

    def _parse_and_select(
        self, raw: Any, request: ShippingEstimateRequest
    ) -> ShippingEstimateResult:
        if not isinstance(raw, list) or len(raw) == 0:
            raise AhaMoveInvalidResponseError(
                "Estimate response must be a non-empty JSON array"
            )

        parsed_items: list[tuple[str, dict[str, Any]]] = []
        for entry in raw:
            if not isinstance(entry, dict):
                raise AhaMoveInvalidResponseError(
                    "Each estimate entry must be a JSON object"
                )
            sid = entry.get("service_id")
            data = entry.get("data")
            if not isinstance(sid, str) or not sid.strip():
                raise AhaMoveInvalidResponseError("Estimate entry missing valid 'service_id'")
            if not isinstance(data, dict):
                raise AhaMoveInvalidResponseError("Estimate entry missing 'data' object")
            parsed_items.append((sid.strip(), data))

        if request.service_id is not None:
            matches = [item for item in parsed_items if item[0] == request.service_id]
        else:
            assert request.service_group is not None
            suffix = f"-{request.service_group}"
            matches = [
                item
                for item in parsed_items
                if item[0] == request.service_group or item[0].endswith(suffix)
            ]

        if len(matches) == 0:
            raise AhaMoveInvalidResponseError(
                "No estimate entry matched the requested service"
            )
        if len(matches) > 1:
            raise AhaMoveInvalidResponseError(
                "Ambiguous estimate response: multiple entries matched requested service"
            )

        matched_service_id, data = matches[0]
        return self._build_result(matched_service_id, data)

    def _build_result(
        self, service_id: str, data: dict[str, Any]
    ) -> ShippingEstimateResult:
        if "total_fee" not in data or data["total_fee"] is None:
            raise AhaMoveInvalidResponseError("Estimate data missing required 'total_fee'")
        total_fee = _parse_non_negative_int(data["total_fee"], "total_fee")

        total_price: int | None = None
        if "total_price" in data and data["total_price"] is not None:
            total_price = _parse_non_negative_int(data["total_price"], "total_price")

        if "distance" not in data or data["distance"] is None:
            raise AhaMoveInvalidResponseError("Estimate data missing required 'distance'")
        distance_km = _parse_non_negative_float(data["distance"], "distance")

        duration_seconds: int | None = None
        if "duration" in data and data["duration"] is not None:
            duration_seconds = _parse_non_negative_int(data["duration"], "duration")

        # Preserve total_fee and total_price distinctly; use total_fee as shipping_fee_vnd
        # (to be verified against real Staging response in P03-V).
        return ShippingEstimateResult(
            provider="AhaMove",
            environment=self._settings.provider_mode,
            service_id=service_id,
            distance_km=distance_km,
            duration_seconds=duration_seconds,
            total_fee=total_fee,
            total_price=total_price,
            shipping_fee_vnd=total_fee,
            fee_source_field="total_fee",
        )
