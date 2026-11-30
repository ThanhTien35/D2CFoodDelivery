import base64
import json

import httpx
import pytest

from app.ahamove_client import (
    AhaMoveApiError,
    AhaMoveClient,
    AhaMoveInvalidResponseError,
)
from app.ahamove_orders import (
    AhaMoveOrderError,
    AhaMoveOrderItem,
    AhaMoveOrderService,
    CreateOrderOutcomeKind,
    CreateOrderRequest,
)
from app.ahamove_shipping import AhaMoveShippingValidationError, DeliveryPoint
from app.config import Settings, load_settings


def _make_jwt(exp: int = 2_000_000_000) -> str:
    h = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    p = base64.urlsafe_b64encode(json.dumps({"iss": "aha", "exp": exp}).encode()).rstrip(b"=").decode()
    return f"{h}.{p}.sig"


def _staging_settings() -> Settings:
    return load_settings(
        env={
            "DELIVERY_PROVIDER_MODE": "AHAMOVE_STAGING",
            "AHAMOVE_API_KEY": "fake_stg_secret_key",
            "AHAMOVE_MOBILE": "84901234567",
            "AHAMOVE_SERVICE_GROUP": "BIKE",
        }
    )


def _pickup(lat: float | None = 10.7769, lng: float | None = 106.7009) -> DeliveryPoint:
    return DeliveryPoint(
        address="123 Duong Mau, Phuong 1, Quan 1, TP Ho Chi Minh, Viet Nam",
        name="D2C Store",
        mobile="84900000001",
        lat=lat,
        lng=lng,
    )


def _dropoff(lat: float | None = 10.7623, lng: float | None = 106.6812) -> DeliveryPoint:
    return DeliveryPoint(
        address="227 Nguyen Van Cu, Cho Quan, Ho Chi Minh 700000, Viet Nam",
        name="Nguyen Van A",
        mobile="0901234567",
        lat=lat,
        lng=lng,
    )


def _base_req(**overrides) -> CreateOrderRequest:
    kwargs = {
        "pickup": _pickup(),
        "dropoff": _dropoff(),
        "service_id": "SGN-BIKE",
        "payment_method": "CASH_BY_RECIPIENT",
        "tracking_number": "D2C-ORD-1-ATT-1",
        "cod_amount": 126000,
        "item_value": 126000,
        "delivery_note": "Goi truoc khi giao",
        "items": (AhaMoveOrderItem(_id="FOOD-1", name="Bun bo Hue", num=2, price=70000),),
    }
    kwargs.update(overrides)
    return CreateOrderRequest(**kwargs)


# ---------------------------------------------------------------------------
# Request & Validation Tests
# ---------------------------------------------------------------------------


def test_create_order_cod_and_prepaid_payload_contract():
    captured: list[tuple[str, str, dict]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        captured.append((req.method, req.url.path, json.loads(req.content)))
        return httpx.Response(
            200,
            json={
                "order_id": "24ABCD",
                "status": "ASSIGNING",
                "shared_link": "https://expressstg.ahamove.com/s/24ABCD",
                "order": {"_id": "24ABCD", "status": "ASSIGNING", "total_fee": 21000, "currency": "VND"},
            },
        )

    settings = _staging_settings()
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        svc = AhaMoveOrderService(client, settings)
        svc.create_order(_base_req())
        svc.create_order(_base_req(payment_method="CASH", cod_amount=0, tracking_number="D2C-ORD-2-ATT-1"))

    assert len(captured) == 2
    m1, p1, b1 = captured[0]
    assert (m1, p1) == ("POST", "/v3/orders")
    assert b1["order_time"] == 0
    assert b1["service_id"] == "SGN-BIKE"
    assert b1["requests"] == []
    assert b1["payment_method"] == "CASH_BY_RECIPIENT"
    assert len(b1["path"]) == 2
    assert b1["path"][0]["name"] == "D2C Store"
    assert b1["path"][1]["cod"] == 126000
    assert b1["path"][1]["item_value"] == 126000
    assert b1["path"][1]["tracking_number"] == "D2C-ORD-1-ATT-1"
    assert b1["path"][1]["remarks"] == "Goi truoc khi giao"
    assert "cod" not in b1 and "cod" not in b1["path"][0]
    assert "promo_code" not in b1 and "quote_id" not in b1 and "group_service_id" not in b1

    _, _, b2 = captured[1]
    assert b2["payment_method"] == "CASH"
    assert "cod" not in b2["path"][1]


def test_address_only_omits_coords_while_coords_preserved():
    p_ao = _base_req(pickup=_pickup(None, None), dropoff=_dropoff(None, None)).to_ahamove_payload()
    assert "lat" not in p_ao["path"][0] and "lng" not in p_ao["path"][0]
    assert "lat" not in p_ao["path"][1] and "lng" not in p_ao["path"][1]

    p_c = _base_req().to_ahamove_payload()
    assert p_c["path"][0]["lat"] == 10.7769 and p_c["path"][0]["lng"] == 106.7009
    assert p_c["path"][1]["lat"] == 10.7623 and p_c["path"][1]["lng"] == 106.6812


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"service_id": ""},
        {"payment_method": "COD"},
        {"payment_method": "MOCK_PREPAID"},
        {"payment_method": "INVALID"},
        {"cod_amount": -1},
        {"cod_amount": True},
        {"cod_amount": 100.5},
        {"item_value": -100},
        {"item_value": False},
        {"order_time": 123456},
        {"tracking_number": ""},
        {"tracking_number": "../etc/passwd"},
        {"tracking_number": "ref\r\ninject"},
        {"tracking_number": "ref/slash"},
        {"dropoff": DeliveryPoint(address="A", name="B", mobile="0901234567", lat=0.0, lng=0.0)},
    ],
)
def test_validation_rejects_invalid_inputs_with_zero_http_requests(bad_kwargs):
    calls = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={})

    with pytest.raises(AhaMoveShippingValidationError):
        req = _base_req(**bad_kwargs)
        with AhaMoveClient(_staging_settings(), transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as c:
            AhaMoveOrderService(c, _staging_settings()).create_order(req)
    assert calls == 0


# ---------------------------------------------------------------------------
# Create Response Tests
# ---------------------------------------------------------------------------


def test_create_response_assigning_and_separate_fees_and_no_fake_driver():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        return httpx.Response(
            200,
            json={
                "order_id": "24XY99",
                "status": "ASSIGNING",
                "shared_link": "https://expressstg.ahamove.com/s/24XY99",
                "order": {
                    "_id": "24XY99",
                    "status": "ASSIGNING",
                    "currency": "VND",
                    "service_id": "SGN-BIKE",
                    "total_fee": 21000,
                    "total_price": 23000,
                    "total_pay": 21000,
                    "distance": 3.08,
                    "duration": 1080,
                },
            },
        )

    settings = _staging_settings()
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as c:
        res = AhaMoveOrderService(c, settings).create_order(_base_req())

    assert res.outcome == CreateOrderOutcomeKind.CREATED
    assert res.provider_order_id == "24XY99"
    assert res.provider_status == "ASSIGNING"
    assert res.shared_link == "https://expressstg.ahamove.com/s/24XY99"
    assert res.financial.total_fee == 21000
    assert res.financial.total_price == 23000
    assert res.financial.total_pay == 21000
    assert res.driver.supplier_id is None
    assert res.driver.supplier_name is None
    assert res.driver.driver_phone is None
    assert res.driver.driver_plate is None


def test_create_response_preserves_id_on_incomplete_or_conflicting_metadata():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        return httpx.Response(
            200,
            json={
                "order_id": "24KEEP",
                "status": "ASSIGNING",
                "shared_link": "http://insecure.example/x",
                "order": {
                    "_id": "24KEEP",
                    "status": "ACCEPTED",  # conflicts with root status
                    "total_fee": 21000.5,  # fractional VND
                    "currency": "USD",
                },
            },
        )

    settings = _staging_settings()
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as c:
        res = AhaMoveOrderService(c, settings).create_order(_base_req())

    assert res.outcome == CreateOrderOutcomeKind.CREATED_METADATA_INCOMPLETE
    assert res.provider_order_id == "24KEEP"
    assert res.provider_status is None
    assert res.shared_link is None
    assert len(res.inconsistencies) >= 3


def test_create_response_conflicting_or_missing_identity_raises_unknown_outcome():
    for bad_body in [
        {"status": "ASSIGNING"},
        {"order_id": "ID1", "order": {"_id": "ID2"}},
        [],
    ]:
        def handler(req: httpx.Request, body=bad_body) -> httpx.Response:
            if req.url.path == "/v3/accounts/token":
                return httpx.Response(200, json={"token": _make_jwt()})
            return httpx.Response(200, json=body)

        settings = _staging_settings()
        with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as c:
            with pytest.raises(AhaMoveOrderError) as exc:
                AhaMoveOrderService(c, settings).create_order(_base_req())
            assert exc.value.outcome == CreateOrderOutcomeKind.UNKNOWN_OUTCOME


# ---------------------------------------------------------------------------
# Error & No-Retry Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "status_code,body_code,expected_outcome,expected_err_code",
    [
        (400, "BAD_REQUEST", CreateOrderOutcomeKind.REJECTED, "BAD_REQUEST"),
        (400, "MISSING_REQUIRED_INFO", CreateOrderOutcomeKind.REJECTED, "MISSING_REQUIRED_INFO"),
        (406, "UNKNOWN_CODE", CreateOrderOutcomeKind.UNKNOWN_OUTCOME, None),
        (409, "DUPLICATE_TRACKING_NUMBER", CreateOrderOutcomeKind.DUPLICATE_OR_CONFLICT, "DUPLICATE_TRACKING_NUMBER"),
        (409, "OTHER_CONFLICT", CreateOrderOutcomeKind.DUPLICATE_OR_CONFLICT, None),
        (500, "INTERNAL_SERVER_ERROR", CreateOrderOutcomeKind.UNKNOWN_OUTCOME, None),
        (503, "SERVICE_UNAVAILABLE", CreateOrderOutcomeKind.UNKNOWN_OUTCOME, None),
    ],
)
def test_create_order_http_errors_never_retry_and_redact_secrets(
    status_code, body_code, expected_outcome, expected_err_code
):
    post_count = 0

    def handler(req: httpx.Request) -> httpx.Response:
        nonlocal post_count
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        post_count += 1
        return httpx.Response(status_code, json={"code": body_code, "secret": "fake_stg_secret_key"})

    settings = _staging_settings()
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as c:
        with pytest.raises(AhaMoveOrderError) as exc:
            AhaMoveOrderService(c, settings).create_order(_base_req())
        assert exc.value.outcome == expected_outcome
        assert exc.value.error_code == expected_err_code
        assert "fake_stg_secret_key" not in str(exc.value)
    assert post_count == 1


def test_create_response_rejects_untrusted_tracking_domain_without_losing_id():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        return httpx.Response(
            200,
            json={
                "order_id": "24DOMAIN",
                "status": "ASSIGNING",
                "shared_link": "https://evil.example.com/s/24DOMAIN",
                "order": {"_id": "24DOMAIN", "status": "ASSIGNING", "total_fee": 21000, "currency": "VND"},
            },
        )

    settings = _staging_settings()
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as c:
        res = AhaMoveOrderService(c, settings).create_order(_base_req())
    assert res.outcome == CreateOrderOutcomeKind.CREATED_METADATA_INCOMPLETE
    assert res.provider_order_id == "24DOMAIN"
    assert res.shared_link is None
    assert "untrusted shared_link domain" in res.inconsistencies


def test_create_order_401_and_timeout_and_network_never_retry():
    for mode in ("401", "timeout", "network", "bad_json"):
        post_count = 0

        def handler(req: httpx.Request, m=mode) -> httpx.Response:
            nonlocal post_count
            if req.url.path == "/v3/accounts/token":
                return httpx.Response(200, json={"token": _make_jwt()})
            post_count += 1
            if m == "401":
                return httpx.Response(401, json={"code": "NOT_AUTHORIZED"})
            if m == "timeout":
                raise httpx.ReadTimeout("timeout", request=req)
            if m == "network":
                raise httpx.ConnectError("reset", request=req)
            return httpx.Response(200, content=b"not-json")

        settings = _staging_settings()
        with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as c:
            with pytest.raises(AhaMoveOrderError) as exc:
                AhaMoveOrderService(c, settings).create_order(_base_req())
            assert exc.value.outcome == CreateOrderOutcomeKind.UNKNOWN_OUTCOME
        assert post_count == 1


# ---------------------------------------------------------------------------
# Detail & Tracking Lookup Tests
# ---------------------------------------------------------------------------


def test_get_order_detail_validates_id_and_parses_completed_with_failed_dropoff():
    seen: list[tuple[str, str]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        seen.append((req.method, req.url.path))
        return httpx.Response(
            200,
            json={
                "_id": "24DETAIL",
                "status": "COMPLETED",
                "sub_status": "RETURNED",
                "service_id": "SGN-BIKE",
                "supplier_id": "SUP-889",
                "supplier_name": "Nguyen Tai Xe",
                "total_fee": 21000,
                "currency": "VND",
                "path": [{}, {"status": "FAILED"}],
            },
        )

    settings = _staging_settings()
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as c:
        res = AhaMoveOrderService(c, settings).get_order_detail("24DETAIL")

    assert seen == [("GET", "/v3/orders/24DETAIL")]
    assert res.provider_order_id == "24DETAIL"
    assert res.provider_status == "COMPLETED"
    assert res.sub_status == "RETURNED"
    assert res.dropoff_statuses == ("FAILED",)
    assert res.driver.supplier_id == "SUP-889"
    assert res.driver.driver_phone is None
    assert res.driver.driver_plate is None


def test_get_order_detail_rejects_mismatched_id_and_unsafe_path():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        return httpx.Response(200, json={"_id": "OTHER_ID", "status": "ASSIGNING"})

    settings = _staging_settings()
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as c:
        svc = AhaMoveOrderService(c, settings)
        with pytest.raises(AhaMoveShippingValidationError):
            svc.get_order_detail("../secret")
        with pytest.raises(AhaMoveInvalidResponseError):
            svc.get_order_detail("24WANTED")


def test_lookup_by_tracking_number_empty_single_multiple_and_404():
    seen_urls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        seen_urls.append(str(req.url))
        if req.url.path.endswith("/TN-EMPTY"):
            return httpx.Response(200, json=[])
        if req.url.path.endswith("/TN-404"):
            return httpx.Response(404, json={"code": "ORDER_NOT_FOUND"})
        if req.url.path.endswith("/TN-MULTI"):
            return httpx.Response(
                200,
                json=[
                    {"_id": "ORD-1", "status": "CANCELLED", "path": [{}, {"tracking_number": "TN-MULTI"}]},
                    {"_id": "ORD-2", "status": "ASSIGNING", "path": [{}, {"tracking_number": "TN-MULTI"}]},
                ],
            )
        return httpx.Response(200, json=[{"_id": "ORD-1", "status": "ASSIGNING"}])

    settings = _staging_settings()
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as c:
        svc = AhaMoveOrderService(c, settings)

        empty = svc.lookup_by_tracking_number("TN-EMPTY", from_time=100, to_time=200)
        assert not empty.found and not empty.not_found_404 and empty.candidates == ()
        assert "from_time=100" in seen_urls[-1] and "to_time=200" in seen_urls[-1]

        nf = svc.lookup_by_tracking_number("TN-404")
        assert not nf.found and nf.not_found_404

        multi = svc.lookup_by_tracking_number("TN-MULTI")
        assert multi.found and len(multi.candidates) == 2
        assert [x.provider_order_id for x in multi.candidates] == ["ORD-1", "ORD-2"]
        assert all(x.tracking_number_matched is True for x in multi.candidates)
