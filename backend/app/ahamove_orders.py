"""AhaMove v3 Create Order, Order Detail, and Tracking Lookup client.

P05-B scope only: client request/response models, validation, error/outcome
classification, and MockTransport-testable service wrapping ``AhaMoveClient``.
Does NOT integrate with Merchant routes, Shipment DB persistence, or Android.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping
from urllib.parse import urlsplit

from .ahamove_client import (
    AhaMoveApiError,
    AhaMoveAuthError,
    AhaMoveClient,
    AhaMoveError,
    AhaMoveInvalidResponseError,
    AhaMoveNetworkError,
    AhaMoveTimeoutError,
)
from .ahamove_shipping import (
    AhaMovePaymentMethod,
    AhaMoveShippingValidationError,
    DeliveryPoint,
)
from .config import Settings

ORDERS_ENDPOINT_PATH = "/v3/orders"
_ALLOWED_PAYMENT_METHODS: frozenset[str] = frozenset({"CASH", "BALANCE", "CASH_BY_RECIPIENT"})
_SERVICE_TOKEN_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]*$")
# Project policy: safe URL path segment (alphanumeric, dot, underscore, hyphen; max 64 chars)
_SAFE_PATH_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_TRUSTED_TRACKING_SCHEMES = frozenset({"https"})
_TRUSTED_TRACKING_HOST_SUFFIXES = (".ahamove.com",)
_DEFINITIVE_REJECTION_CODES = frozenset({
    "BAD_REQUEST",
    "MISSING_REQUIRED_INFO",
    "INVALID_DATA",
    "NOT_ALLOW_CHANGE_PICKUP_ADDRESS",
})


class CreateOrderOutcomeKind(str, Enum):
    """Explicit outcome classification for Create Order attempts."""

    CREATED = "CREATED"
    CREATED_METADATA_INCOMPLETE = "CREATED_METADATA_INCOMPLETE"
    REJECTED = "REJECTED"
    DUPLICATE_OR_CONFLICT = "DUPLICATE_OR_CONFLICT"
    UNKNOWN_OUTCOME = "UNKNOWN_OUTCOME"


class AhaMoveOrderError(AhaMoveError):
    """Structured error carrying Create Order outcome classification without leaking secrets."""

    def __init__(
        self,
        message: str,
        *,
        outcome: CreateOrderOutcomeKind,
        status_code: int | None = None,
        error_code: str | None = None,
    ) -> None:
        self.outcome = outcome
        self.status_code = status_code
        self.error_code = error_code
        super().__init__(message)


def _validate_safe_path_token(value: str, field_name: str) -> str:
    if not isinstance(value, str):
        raise AhaMoveShippingValidationError(f"{field_name} must be a string")
    cleaned = value.strip()
    if not cleaned or not _SAFE_PATH_TOKEN_RE.match(cleaned) or ".." in cleaned:
        raise AhaMoveShippingValidationError(
            f"{field_name} contains invalid or unsafe path characters"
        )
    return cleaned


def _validate_non_negative_vnd(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        if isinstance(value, float) and math.isfinite(value) and value == int(value) and value >= 0:
            raise AhaMoveShippingValidationError(f"{field_name} must be an integer VND amount")
        raise AhaMoveShippingValidationError(f"{field_name} must be a non-negative integer VND amount")
    if value < 0:
        raise AhaMoveShippingValidationError(f"{field_name} must be >= 0")
    return value


def _validate_point_no_zero_zero(point: DeliveryPoint, label: str) -> None:
    if not isinstance(point, DeliveryPoint):
        raise AhaMoveShippingValidationError(f"{label} must be a DeliveryPoint")
    if point.lat == 0.0 and point.lng == 0.0:
        raise AhaMoveShippingValidationError(f"{label}: (0.0, 0.0) placeholder coordinates are not allowed")


def _try_parse_non_negative_int(value: Any) -> tuple[int | None, str | None]:
    if value is None:
        return None, None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None, "non-numeric money field"
    val_f = float(value)
    if not math.isfinite(val_f) or val_f < 0:
        return None, "negative or non-finite money field"
    if val_f != int(val_f):
        return None, "fractional VND money field"
    return int(val_f), None


def _sanitize_shared_link(raw: Any) -> tuple[str | None, bool, str | None]:
    if raw is None:
        return None, False, None
    if not isinstance(raw, str) or not raw.strip():
        return None, False, "invalid shared_link type"
    cleaned = raw.strip()
    parsed = urlsplit(cleaned)
    if parsed.scheme.lower() not in _TRUSTED_TRACKING_SCHEMES or not parsed.netloc:
        return None, False, "untrusted shared_link URL scheme"
    if parsed.username or parsed.password:
        return None, False, "shared_link must not contain credentials"
    if parsed.port is not None:
        return None, False, "shared_link must not specify non-default port"
    host = (parsed.hostname or "").lower()
    if not host or not any(host == s.lstrip(".") or host.endswith(s) for s in _TRUSTED_TRACKING_HOST_SUFFIXES):
        return None, False, "untrusted shared_link domain"
    return cleaned, True, None


@dataclass(frozen=True)
class AhaMoveOrderItem:
    _id: str
    name: str
    num: int
    price: int

    def __post_init__(self) -> None:
        if not isinstance(self._id, str) or not self._id.strip():
            raise AhaMoveShippingValidationError("item._id must not be empty")
        if not isinstance(self.name, str) or not self.name.strip():
            raise AhaMoveShippingValidationError("item.name must not be empty")
        if isinstance(self.num, bool) or not isinstance(self.num, int) or self.num <= 0:
            raise AhaMoveShippingValidationError("item.num must be a positive integer")
        _validate_non_negative_vnd(self.price, "item.price")
        object.__setattr__(self, "_id", self._id.strip())
        object.__setattr__(self, "name", self.name.strip())

    def to_dict(self) -> dict[str, Any]:
        return {
            "_id": self._id,
            "num": self.num,
            "name": self.name,
            "price": self.price,
        }


@dataclass(frozen=True)
class CreateOrderRequest:
    pickup: DeliveryPoint
    dropoff: DeliveryPoint
    service_id: str
    payment_method: AhaMovePaymentMethod
    tracking_number: str
    cod_amount: int = 0
    item_value: int = 0
    delivery_note: str = ""
    items: tuple[AhaMoveOrderItem, ...] = ()
    order_time: int = 0

    def __post_init__(self) -> None:
        _validate_point_no_zero_zero(self.pickup, "pickup")
        _validate_point_no_zero_zero(self.dropoff, "dropoff")

        if not isinstance(self.service_id, str) or not self.service_id.strip():
            raise AhaMoveShippingValidationError("service_id must not be empty")
        sid = self.service_id.strip().upper()
        if not _SERVICE_TOKEN_RE.match(sid):
            raise AhaMoveShippingValidationError("Invalid service_id format")
        object.__setattr__(self, "service_id", sid)

        if not isinstance(self.payment_method, str) or self.payment_method not in _ALLOWED_PAYMENT_METHODS:
            raise AhaMoveShippingValidationError(
                f"payment_method must be one of {sorted(_ALLOWED_PAYMENT_METHODS)}"
            )

        tn = _validate_safe_path_token(self.tracking_number, "tracking_number")
        object.__setattr__(self, "tracking_number", tn)

        cod = _validate_non_negative_vnd(self.cod_amount, "cod_amount")
        iv = _validate_non_negative_vnd(self.item_value, "item_value")
        object.__setattr__(self, "cod_amount", cod)
        object.__setattr__(self, "item_value", iv)

        if isinstance(self.order_time, bool) or self.order_time != 0:
            raise AhaMoveShippingValidationError("Only immediate delivery (order_time=0) is supported")

        if not isinstance(self.delivery_note, str):
            raise AhaMoveShippingValidationError("delivery_note must be a string")
        object.__setattr__(self, "delivery_note", self.delivery_note.strip())

    def to_ahamove_payload(self) -> dict[str, Any]:
        pickup_dict = self.pickup.to_path_dict()
        dropoff_dict = self.dropoff.to_path_dict()
        dropoff_dict["tracking_number"] = self.tracking_number
        if self.cod_amount > 0:
            dropoff_dict["cod"] = self.cod_amount
        if self.item_value > 0:
            dropoff_dict["item_value"] = self.item_value
        if self.delivery_note:
            dropoff_dict["remarks"] = self.delivery_note

        payload: dict[str, Any] = {
            "order_time": self.order_time,
            "service_id": self.service_id,
            "requests": [],
            "payment_method": self.payment_method,
            "path": [pickup_dict, dropoff_dict],
        }
        if self.items:
            payload["items"] = [it.to_dict() for it in self.items]
        if self.delivery_note:
            payload["remarks"] = self.delivery_note
        return payload


@dataclass(frozen=True)
class ProviderFinancialMetadata:
    total_fee: int | None = None
    total_price: int | None = None
    total_pay: int | None = None
    currency: str | None = None
    cod: int | None = None
    item_value: int | None = None
    payment_method: str | None = None
    inconsistency_reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class ProviderDriverMetadata:
    supplier_id: str | None = None
    supplier_name: str | None = None
    driver_phone: str | None = None
    driver_plate: str | None = None
    supplier_id_explicit_null: bool = False
    supplier_name_explicit_null: bool = False


@dataclass(frozen=True)
class CreateOrderResult:
    outcome: CreateOrderOutcomeKind
    provider_order_id: str | None
    provider_status: str | None
    sub_status: str | None
    shared_link: str | None
    service_id: str | None
    distance_km: float | None
    duration_seconds: int | None
    financial: ProviderFinancialMetadata
    driver: ProviderDriverMetadata
    inconsistencies: tuple[str, ...] = ()


@dataclass(frozen=True)
class OrderDetailResult:
    provider_order_id: str
    provider_status: str | None
    sub_status: str | None
    shared_link: str | None
    service_id: str | None
    financial: ProviderFinancialMetadata
    driver: ProviderDriverMetadata
    dropoff_statuses: tuple[str | None, ...] = ()
    tracking_number: str | None = None
    accept_time: int | None = None
    board_time: int | None = None
    complete_time: int | None = None
    cancel_time: int | None = None
    latest_event_time: int | None = None
    inconsistencies: tuple[str, ...] = ()


@dataclass(frozen=True)
class TrackingLookupCandidate:
    provider_order_id: str
    provider_status: str | None
    tracking_number_matched: bool | None
    shared_link: str | None
    financial: ProviderFinancialMetadata
    driver: ProviderDriverMetadata
    service_id: str | None = None
    pickup_address: str | None = None
    pickup_mobile: str | None = None
    dropoff_address: str | None = None
    dropoff_mobile: str | None = None
    inconsistencies: tuple[str, ...] = ()


@dataclass(frozen=True)
class TrackingLookupResult:
    tracking_number: str
    found: bool
    not_found_404: bool
    candidates: tuple[TrackingLookupCandidate, ...] = ()


def _parse_financial_metadata(order_obj: Mapping[str, Any]) -> ProviderFinancialMetadata:
    reasons: list[str] = []

    parsed_fees: dict[str, int | None] = {}
    for key in ("total_fee", "total_price", "total_pay"):
        val, err = _try_parse_non_negative_int(order_obj.get(key))
        if err is not None:
            reasons.append(f"{key}: {err}")
        parsed_fees[key] = val

    currency = order_obj.get("currency")
    clean_curr: str | None = None
    if currency is not None:
        if not isinstance(currency, str) or not currency.strip():
            reasons.append("currency: invalid")
        else:
            clean_curr = currency.strip().upper()
            if clean_curr != "VND":
                reasons.append(f"currency: unexpected {clean_curr}")

    cod_val: int | None = None
    iv_val: int | None = None
    path = order_obj.get("path")
    if isinstance(path, list) and len(path) >= 2 and isinstance(path[1], Mapping):
        cod_val, cod_err = _try_parse_non_negative_int(path[1].get("cod"))
        if cod_err:
            reasons.append(f"path[1].cod: {cod_err}")
        iv_val, iv_err = _try_parse_non_negative_int(path[1].get("item_value"))
        if iv_err:
            reasons.append(f"path[1].item_value: {iv_err}")

    pm = order_obj.get("payment_method")
    clean_pm = pm.strip() if isinstance(pm, str) and pm.strip() else None

    return ProviderFinancialMetadata(
        total_fee=parsed_fees["total_fee"],
        total_price=parsed_fees["total_price"],
        total_pay=parsed_fees["total_pay"],
        currency=clean_curr,
        cod=cod_val,
        item_value=iv_val,
        payment_method=clean_pm,
        inconsistency_reasons=tuple(reasons),
    )


def _parse_driver_metadata(order_obj: Mapping[str, Any]) -> ProviderDriverMetadata:
    sid = order_obj.get("supplier_id")
    sname = order_obj.get("supplier_name")
    clean_sid = sid.strip() if isinstance(sid, str) and sid.strip() else None
    clean_sname = sname.strip() if isinstance(sname, str) and sname.strip() else None
    sid_null = "supplier_id" in order_obj and (sid is None or (isinstance(sid, str) and not sid.strip()))
    sname_null = "supplier_name" in order_obj and (sname is None or (isinstance(sname, str) and not sname.strip()))
    # supplier_id is NOT assumed to be a callable phone number; license_plate is not returned here.
    return ProviderDriverMetadata(
        supplier_id=clean_sid,
        supplier_name=clean_sname,
        driver_phone=None,
        driver_plate=None,
        supplier_id_explicit_null=sid_null,
        supplier_name_explicit_null=sname_null,
    )


def _parse_create_response(data: Any) -> CreateOrderResult:
    if not isinstance(data, Mapping):
        raise AhaMoveOrderError(
            "Create Order response JSON must be an object",
            outcome=CreateOrderOutcomeKind.UNKNOWN_OUTCOME,
        )

    root_id = data.get("order_id")
    nested = data.get("order")
    nested_obj: Mapping[str, Any] = nested if isinstance(nested, Mapping) else {}
    nested_id = nested_obj.get("_id")

    clean_root_id = root_id.strip() if isinstance(root_id, str) and root_id.strip() else None
    clean_nested_id = nested_id.strip() if isinstance(nested_id, str) and nested_id.strip() else None

    if clean_root_id and clean_nested_id and clean_root_id != clean_nested_id:
        raise AhaMoveOrderError(
            "Conflicting provider order identity in Create Order response",
            outcome=CreateOrderOutcomeKind.UNKNOWN_OUTCOME,
        )

    provider_id = clean_root_id or clean_nested_id
    if not provider_id:
        raise AhaMoveOrderError(
            "Create Order response missing provider order identity",
            outcome=CreateOrderOutcomeKind.UNKNOWN_OUTCOME,
        )

    inconsistencies: list[str] = []

    root_status = data.get("status")
    nested_status = nested_obj.get("status")
    clean_r_status = root_status.strip() if isinstance(root_status, str) and root_status.strip() else None
    clean_n_status = nested_status.strip() if isinstance(nested_status, str) and nested_status.strip() else None
    if clean_r_status and clean_n_status and clean_r_status != clean_n_status:
        inconsistencies.append(f"conflicting status: {clean_r_status} vs {clean_n_status}")
        resolved_status = None
    else:
        resolved_status = clean_r_status or clean_n_status

    sub_status_raw = nested_obj.get("sub_status") or data.get("sub_status")
    sub_status = sub_status_raw.strip() if isinstance(sub_status_raw, str) and sub_status_raw.strip() else None

    shared_link, link_trusted, link_err = _sanitize_shared_link(
        data.get("shared_link") or nested_obj.get("shared_link")
    )
    if link_err:
        inconsistencies.append(link_err)

    svc_raw = nested_obj.get("service_id") or data.get("service_id")
    service_id = svc_raw.strip() if isinstance(svc_raw, str) and svc_raw.strip() else None

    dist_km: float | None = None
    dist_raw = nested_obj.get("distance")
    if dist_raw is not None and not isinstance(dist_raw, bool) and isinstance(dist_raw, (int, float)):
        if math.isfinite(float(dist_raw)) and float(dist_raw) >= 0:
            dist_km = float(dist_raw)

    dur_sec: int | None = None
    dur_raw = nested_obj.get("duration")
    if dur_raw is not None and not isinstance(dur_raw, bool) and isinstance(dur_raw, (int, float)):
        if math.isfinite(float(dur_raw)) and float(dur_raw) >= 0:
            dur_sec = int(dur_raw)

    fin_source = nested_obj if nested_obj else data
    financial = _parse_financial_metadata(fin_source)
    inconsistencies.extend(financial.inconsistency_reasons)
    driver = _parse_driver_metadata(fin_source)

    outcome = (
        CreateOrderOutcomeKind.CREATED_METADATA_INCOMPLETE
        if inconsistencies
        else CreateOrderOutcomeKind.CREATED
    )

    return CreateOrderResult(
        outcome=outcome,
        provider_order_id=provider_id,
        provider_status=resolved_status,
        sub_status=sub_status,
        shared_link=shared_link,
        service_id=service_id,
        distance_km=dist_km,
        duration_seconds=dur_sec,
        financial=financial,
        driver=driver,
        inconsistencies=tuple(inconsistencies),
    )


class AhaMoveOrderService:
    """Client-level wrapper for AhaMove v3 Order creation, detail, and tracking lookup."""

    def __init__(self, client: AhaMoveClient, settings: Settings) -> None:
        self._client = client
        self._settings = settings

    def create_order(self, req: CreateOrderRequest) -> CreateOrderResult:
        payload = req.to_ahamove_payload()
        try:
            response = self._client.request(
                "POST",
                ORDERS_ENDPOINT_PATH,
                idempotent=False,
                json=payload,
            )
        except AhaMoveTimeoutError as exc:
            raise AhaMoveOrderError(
                "Create Order timed out; outcome unknown",
                outcome=CreateOrderOutcomeKind.UNKNOWN_OUTCOME,
            ) from exc
        except AhaMoveNetworkError as exc:
            raise AhaMoveOrderError(
                "Create Order network error; outcome unknown",
                outcome=CreateOrderOutcomeKind.UNKNOWN_OUTCOME,
            ) from exc
        except AhaMoveAuthError as exc:
            raise AhaMoveOrderError(
                "Create Order authentication error",
                outcome=CreateOrderOutcomeKind.UNKNOWN_OUTCOME,
                status_code=401,
            ) from exc
        except AhaMoveInvalidResponseError as exc:
            raise AhaMoveOrderError(
                "Create Order auth/transport returned invalid response",
                outcome=CreateOrderOutcomeKind.UNKNOWN_OUTCOME,
            ) from exc
        except AhaMoveApiError as exc:
            msg_str = str(exc)
            if exc.status_code == 409:
                dup_code = "DUPLICATE_TRACKING_NUMBER" if "DUPLICATE_TRACKING_NUMBER" in msg_str else None
                raise AhaMoveOrderError(
                    "Create Order conflict; reconciliation required",
                    outcome=CreateOrderOutcomeKind.DUPLICATE_OR_CONFLICT,
                    status_code=409,
                    error_code=dup_code,
                ) from exc
            matched_rej = next((c for c in _DEFINITIVE_REJECTION_CODES if c in msg_str), None)
            if exc.status_code in (400, 402, 406, 422) and matched_rej is not None:
                raise AhaMoveOrderError(
                    f"Create Order rejected by provider (HTTP {exc.status_code}: {matched_rej})",
                    outcome=CreateOrderOutcomeKind.REJECTED,
                    status_code=exc.status_code,
                    error_code=matched_rej,
                ) from exc
            raise AhaMoveOrderError(
                f"Create Order failed with ambiguous HTTP {exc.status_code}",
                outcome=CreateOrderOutcomeKind.UNKNOWN_OUTCOME,
                status_code=exc.status_code,
            ) from exc

        try:
            data = response.json()
        except ValueError as exc:
            raise AhaMoveOrderError(
                "Create Order HTTP 2xx returned invalid JSON; outcome unknown",
                outcome=CreateOrderOutcomeKind.UNKNOWN_OUTCOME,
                status_code=response.status_code,
            ) from exc

        return _parse_create_response(data)

    def get_order_detail(self, provider_order_id: str) -> OrderDetailResult:
        clean_id = _validate_safe_path_token(provider_order_id, "provider_order_id")
        response = self._client.request(
            "GET",
            f"{ORDERS_ENDPOINT_PATH}/{clean_id}",
            idempotent=True,
        )
        try:
            data = response.json()
        except ValueError:
            raise AhaMoveInvalidResponseError("Order detail response is not valid JSON") from None
        if not isinstance(data, Mapping):
            raise AhaMoveInvalidResponseError("Order detail response must be a JSON object")

        resp_id = data.get("_id")
        clean_resp_id = resp_id.strip() if isinstance(resp_id, str) and resp_id.strip() else None
        if not clean_resp_id:
            raise AhaMoveInvalidResponseError("Order detail response missing '_id'")
        if clean_resp_id != clean_id:
            raise AhaMoveInvalidResponseError(
                f"Order detail '_id' mismatch: expected {clean_id!r}, got {clean_resp_id!r}"
            )

        inconsistencies: list[str] = []
        status_raw = data.get("status")
        status_val = status_raw.strip() if isinstance(status_raw, str) and status_raw.strip() else None
        sub_raw = data.get("sub_status")
        sub_val = sub_raw.strip() if isinstance(sub_raw, str) and sub_raw.strip() else None
        shared_link, _, link_err = _sanitize_shared_link(data.get("shared_link"))
        if link_err:
            inconsistencies.append(link_err)
        svc_raw = data.get("service_id")
        service_id = svc_raw.strip() if isinstance(svc_raw, str) and svc_raw.strip() else None

        dropoff_statuses: list[str | None] = []
        tracking_number: str | None = None
        path = data.get("path")
        if isinstance(path, list) and len(path) >= 2:
            if isinstance(path[1], Mapping):
                tn_raw = path[1].get("tracking_number")
                if isinstance(tn_raw, str) and tn_raw.strip():
                    tracking_number = tn_raw.strip()
            for stop in path[1:]:
                if isinstance(stop, Mapping):
                    st = stop.get("status")
                    dropoff_statuses.append(st.strip() if isinstance(st, str) and st.strip() else None)

        accept_time, _ = _try_parse_non_negative_int(data.get("accept_time"))
        board_time, _ = _try_parse_non_negative_int(data.get("board_time"))
        complete_time, _ = _try_parse_non_negative_int(data.get("complete_time"))
        cancel_time, _ = _try_parse_non_negative_int(data.get("cancel_time"))
        event_times = [t for t in (accept_time, board_time, complete_time, cancel_time) if t is not None]
        latest_event_time = max(event_times) if event_times else None

        financial = _parse_financial_metadata(data)
        inconsistencies.extend(financial.inconsistency_reasons)
        driver = _parse_driver_metadata(data)

        return OrderDetailResult(
            provider_order_id=clean_resp_id,
            provider_status=status_val,
            sub_status=sub_val,
            shared_link=shared_link,
            service_id=service_id,
            financial=financial,
            driver=driver,
            dropoff_statuses=tuple(dropoff_statuses),
            tracking_number=tracking_number,
            accept_time=accept_time,
            board_time=board_time,
            complete_time=complete_time,
            cancel_time=cancel_time,
            latest_event_time=latest_event_time,
            inconsistencies=tuple(inconsistencies),
        )

    def lookup_by_tracking_number(
        self,
        tracking_number: str,
        *,
        from_time: int | None = None,
        to_time: int | None = None,
    ) -> TrackingLookupResult:
        clean_tn = _validate_safe_path_token(tracking_number, "tracking_number")
        params: dict[str, int] = {}
        if from_time is not None:
            if isinstance(from_time, bool) or not isinstance(from_time, int) or from_time < 0:
                raise AhaMoveShippingValidationError("from_time must be a non-negative integer timestamp")
            params["from_time"] = from_time
        if to_time is not None:
            if isinstance(to_time, bool) or not isinstance(to_time, int) or to_time < 0:
                raise AhaMoveShippingValidationError("to_time must be a non-negative integer timestamp")
            params["to_time"] = to_time
        if from_time is not None and to_time is not None and from_time > to_time:
            raise AhaMoveShippingValidationError("from_time must be <= to_time")

        try:
            response = self._client.request(
                "GET",
                f"{ORDERS_ENDPOINT_PATH}/tracks/{clean_tn}",
                idempotent=True,
                params=params or None,
            )
        except AhaMoveApiError as exc:
            if exc.status_code == 404:
                return TrackingLookupResult(
                    tracking_number=clean_tn,
                    found=False,
                    not_found_404=True,
                    candidates=(),
                )
            raise

        try:
            data = response.json()
        except ValueError:
            raise AhaMoveInvalidResponseError("Tracking lookup response is not valid JSON") from None
        if not isinstance(data, list):
            raise AhaMoveInvalidResponseError("Tracking lookup response must be a JSON array")

        candidates: list[TrackingLookupCandidate] = []
        for entry in data:
            if not isinstance(entry, Mapping):
                raise AhaMoveInvalidResponseError("Each tracking lookup item must be a JSON object")
            oid = entry.get("_id") or entry.get("order_id")
            clean_oid = oid.strip() if isinstance(oid, str) and oid.strip() else None
            if not clean_oid:
                raise AhaMoveInvalidResponseError("Tracking lookup item missing order identity")

            inconsistencies: list[str] = []
            st_raw = entry.get("status")
            st_val = st_raw.strip() if isinstance(st_raw, str) and st_raw.strip() else None
            shared_link, _, link_err = _sanitize_shared_link(entry.get("shared_link"))
            if link_err:
                inconsistencies.append(link_err)

            matched: bool | None = None
            pickup_addr: str | None = None
            pickup_mob: str | None = None
            dropoff_addr: str | None = None
            dropoff_mob: str | None = None
            path = entry.get("path")
            if isinstance(path, list):
                if len(path) >= 1 and isinstance(path[0], Mapping):
                    pa = path[0].get("address")
                    pm = path[0].get("mobile")
                    pickup_addr = pa.strip() if isinstance(pa, str) and pa.strip() else None
                    pickup_mob = pm.strip() if isinstance(pm, str) and pm.strip() else None
                if len(path) >= 2 and isinstance(path[1], Mapping):
                    da = path[1].get("address")
                    dm = path[1].get("mobile")
                    dropoff_addr = da.strip() if isinstance(da, str) and da.strip() else None
                    dropoff_mob = dm.strip() if isinstance(dm, str) and dm.strip() else None
                    tn_in_path = path[1].get("tracking_number")
                    if isinstance(tn_in_path, str) and tn_in_path.strip():
                        matched = tn_in_path.strip() == clean_tn
                        if not matched:
                            inconsistencies.append("tracking_number mismatch in response path")

            svc_raw = entry.get("service_id")
            svc_val = svc_raw.strip() if isinstance(svc_raw, str) and svc_raw.strip() else None

            fin = _parse_financial_metadata(entry)
            inconsistencies.extend(fin.inconsistency_reasons)
            drv = _parse_driver_metadata(entry)

            candidates.append(
                TrackingLookupCandidate(
                    provider_order_id=clean_oid,
                    provider_status=st_val,
                    tracking_number_matched=matched,
                    shared_link=shared_link,
                    financial=fin,
                    driver=drv,
                    service_id=svc_val,
                    pickup_address=pickup_addr,
                    pickup_mobile=pickup_mob,
                    dropoff_address=dropoff_addr,
                    dropoff_mobile=dropoff_mob,
                    inconsistencies=tuple(inconsistencies),
                )
            )

        return TrackingLookupResult(
            tracking_number=clean_tn,
            found=len(candidates) > 0,
            not_found_404=False,
            candidates=tuple(candidates),
        )
