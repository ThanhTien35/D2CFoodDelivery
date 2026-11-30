import base64
import json
import math
import httpx
import pytest

from app.ahamove_client import (
    AhaMoveApiError,
    AhaMoveAuthError,
    AhaMoveClient,
    AhaMoveInvalidResponseError,
    AhaMoveNetworkError,
    AhaMoveTimeoutError,
)
from app.ahamove_shipping import (
    AhaMoveShippingService,
    AhaMoveShippingValidationError,
    DeliveryPoint,
    ShippingEstimateRequest,
)
from app.config import AhaMoveConfigError, ProviderMode, load_settings


def _make_jwt(exp: int = 2_000_000_000) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    payload = (
        base64.urlsafe_b64encode(json.dumps({"iss": "aha", "exp": exp}).encode())
        .rstrip(b"=")
        .decode()
    )
    return f"{header}.{payload}.sig"


def _staging_settings(**overrides: str):
    env = {
        "DELIVERY_PROVIDER_MODE": "AHAMOVE_STAGING",
        "AHAMOVE_API_KEY": "fake_stg_key",
        "AHAMOVE_MOBILE": "84901234567",
        "AHAMOVE_SERVICE_GROUP": "BIKE",
    }
    env.update(overrides)
    return load_settings(env=env)


def _pickup() -> DeliveryPoint:
    return DeliveryPoint(
        address="100 Duong So 1, Quan 1, TP Ho Chi Minh",
        name="Quan Demo",
        mobile="0901112223",
    )


def _dropoff(lat: float | None = None, lng: float | None = None) -> DeliveryPoint:
    return DeliveryPoint(
        address="200 Duong So 2, Quan 3, TP Ho Chi Minh",
        name="Khach Hang",
        mobile="0904445556",
        lat=lat,
        lng=lng,
    )


# ---------------------------------------------------------------------------
# Request & Validation Tests
# ---------------------------------------------------------------------------


def test_config_service_group_validation():
    settings = _staging_settings(AHAMOVE_SERVICE_GROUP="bike")
    assert settings.ahamove_service_group == "BIKE"

    with pytest.raises(AhaMoveConfigError, match="AHAMOVE_SERVICE_GROUP"):
        _staging_settings(AHAMOVE_SERVICE_GROUP="BIKE INVALID!")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"address": "", "name": "A", "mobile": "0901234567"},
        {"address": "   ", "name": "A", "mobile": "0901234567"},
        {"address": "123 Le Loi", "name": "", "mobile": "0901234567"},
        {"address": "123 Le Loi", "name": "A", "mobile": "12345"},
        {"address": "123 Le Loi", "name": "A", "mobile": "0901234567", "lat": 10.7},
        {"address": "123 Le Loi", "name": "A", "mobile": "0901234567", "lng": 106.6},
        {"address": "123 Le Loi", "name": "A", "mobile": "0901234567", "lat": 91.0, "lng": 106.6},
        {"address": "123 Le Loi", "name": "A", "mobile": "0901234567", "lat": 10.7, "lng": 181.0},
        {"address": "123 Le Loi", "name": "A", "mobile": "0901234567", "lat": math.nan, "lng": 106.6},
        {"address": "123 Le Loi", "name": "A", "mobile": "0901234567", "lat": True, "lng": 106.6},
    ],
)
def test_delivery_point_validation_rejects_invalid_inputs(kwargs):
    with pytest.raises(AhaMoveShippingValidationError):
        DeliveryPoint(**kwargs)


def test_address_only_request_omits_lat_lng_and_no_promo_code():
    seen_requests: list[tuple[str, str, str | None, dict]] = []
    expected_token = _make_jwt()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": expected_token})
        seen_requests.append(
            (
                request.method,
                str(request.url),
                request.headers.get("Authorization"),
                json.loads(request.content),
            )
        )
        return httpx.Response(
            200,
            json=[
                {
                    "service_id": "SGN-BIKE",
                    "data": {"distance": 3.4, "duration": 900, "total_fee": 24000, "total_price": 24000},
                }
            ],
        )

    settings = _staging_settings()
    req = ShippingEstimateRequest(
        pickup=_pickup(),
        dropoff=_dropoff(),
        service_group=settings.ahamove_service_group,
        cod_amount=150000,
    )
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        service = AhaMoveShippingService(client, settings)
        result = service.estimate(req)

    assert result.shipping_fee_vnd == 24000
    assert len(seen_requests) == 1
    method, url, auth_header, body = seen_requests[0]
    assert method == "POST"
    assert url == "https://partner-apistg.ahamove.com/v3/orders/estimates"
    assert auth_header == f"Bearer {expected_token}"
    assert "lat" not in body["path"][0] and "lng" not in body["path"][0]
    assert "lat" not in body["path"][1] and "lng" not in body["path"][1]
    assert body["path"][1]["cod"] == 150000
    assert body["group_services"] == [{"_id": "BIKE", "group_requests": []}]
    assert "promo_code" not in body


def test_request_with_valid_coordinates_includes_lat_lng():
    captured_body: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        captured_body.update(json.loads(request.content))
        return httpx.Response(
            200,
            json=[{"service_id": "SGN-BIKE", "data": {"distance": 2.1, "total_fee": 18000}}],
        )

    settings = _staging_settings()
    req = ShippingEstimateRequest(
        pickup=DeliveryPoint(address="Pickup", name="Shop", mobile="0901112223", lat=10.77, lng=106.66),
        dropoff=_dropoff(lat=10.80, lng=106.71),
        service_group="BIKE",
    )
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        AhaMoveShippingService(client, settings).estimate(req)

    assert captured_body["path"][0]["lat"] == 10.77
    assert captured_body["path"][0]["lng"] == 106.66
    assert captured_body["path"][1]["lat"] == 10.80
    assert captured_body["path"][1]["lng"] == 106.71


def test_post_estimate_never_retries_on_401():
    auth_calls = 0
    est_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls, est_calls
        if request.url.path == "/v3/accounts/token":
            auth_calls += 1
            return httpx.Response(200, json={"token": _make_jwt()})
        est_calls += 1
        return httpx.Response(401, json={"code": "NOT_AUTHORIZED"})

    settings = _staging_settings()
    req = ShippingEstimateRequest(pickup=_pickup(), dropoff=_dropoff(), service_group="BIKE")
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        with pytest.raises(AhaMoveAuthError):
            AhaMoveShippingService(client, settings).estimate(req)
    assert auth_calls == 1
    assert est_calls == 1


# ---------------------------------------------------------------------------
# Response Parsing & Anti-Hardcode Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fee,dist,dur",
    [
        (22000, 1.8, 600),
        (47500, 6.4, 1450),
        (125000, 14.2, 2900),
        (0, 0.0, 0),
    ],
)
def test_dynamic_response_parsing_and_zero_fee_allowed(fee, dist, dur):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        return httpx.Response(
            200,
            json=[
                {
                    "service_id": "SGN-BIKE",
                    "data": {"distance": dist, "duration": dur, "total_fee": fee, "total_price": fee},
                }
            ],
        )

    settings = _staging_settings()
    req = ShippingEstimateRequest(pickup=_pickup(), dropoff=_dropoff(), service_group="BIKE")
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        res = AhaMoveShippingService(client, settings).estimate(req)

    assert res.provider == "AhaMove"
    assert res.environment == ProviderMode.AHAMOVE_STAGING
    assert res.service_id == "SGN-BIKE"
    assert res.shipping_fee_vnd == fee
    assert res.total_fee == fee
    assert res.total_price == fee
    assert res.distance_km == dist
    assert res.duration_seconds == dur
    assert res.fee_source_field == "total_fee"


def test_multi_service_response_selects_matching_group_and_preserves_distinct_price():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        return httpx.Response(
            200,
            json=[
                {"service_id": "SGN-ECO", "data": {"distance": 5.0, "total_fee": 25000}},
                {"service_id": "SGN-BIKE", "data": {"distance": 5.0, "total_fee": 32000, "total_price": 29000}},
            ],
        )

    settings = _staging_settings()
    req = ShippingEstimateRequest(pickup=_pickup(), dropoff=_dropoff(), service_group="BIKE")
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        res = AhaMoveShippingService(client, settings).estimate(req)

    assert res.service_id == "SGN-BIKE"
    assert res.total_fee == 32000
    assert res.total_price == 29000
    assert res.shipping_fee_vnd == 32000


def test_ambiguous_multi_city_group_match_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        return httpx.Response(
            200,
            json=[
                {"service_id": "SGN-BIKE", "data": {"distance": 5.0, "total_fee": 32000}},
                {"service_id": "HAN-BIKE", "data": {"distance": 5.0, "total_fee": 30000}},
            ],
        )

    settings = _staging_settings()
    req = ShippingEstimateRequest(pickup=_pickup(), dropoff=_dropoff(), service_group="BIKE")
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        with pytest.raises(AhaMoveInvalidResponseError, match="Ambiguous"):
            AhaMoveShippingService(client, settings).estimate(req)


@pytest.mark.parametrize(
    "bad_json",
    [
        [],
        {"service_id": "SGN-BIKE"},
        ["not-dict"],
        [{"data": {"distance": 1.0, "total_fee": 20000}}],
        [{"service_id": "SGN-BIKE"}],
        [{"service_id": "SGN-BIKE", "data": {"distance": 1.0}}],
        [{"service_id": "SGN-BIKE", "data": {"distance": 1.0, "total_fee": None}}],
        [{"service_id": "SGN-BIKE", "data": {"distance": 1.0, "total_fee": -1000}}],
        [{"service_id": "SGN-BIKE", "data": {"distance": 1.0, "total_fee": True}}],
        [{"service_id": "SGN-BIKE", "data": {"distance": 1.0, "total_fee": 123.45}}],
        [{"service_id": "SGN-BIKE", "data": {"total_fee": 20000}}],
        [{"service_id": "SGN-BIKE", "data": {"distance": -1.0, "total_fee": 20000}}],
        [{"service_id": "SGN-BIKE", "data": {"distance": False, "total_fee": 20000}}],
        [{"service_id": "SGN-TRUCK-500", "data": {"distance": 1.0, "total_fee": 50000}}],
    ],
)
def test_invalid_estimate_responses_rejected_without_fallback(bad_json):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        return httpx.Response(200, json=bad_json)

    settings = _staging_settings()
    req = ShippingEstimateRequest(pickup=_pickup(), dropoff=_dropoff(), service_group="BIKE")
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        with pytest.raises(AhaMoveInvalidResponseError):
            AhaMoveShippingService(client, settings).estimate(req)


# ---------------------------------------------------------------------------
# Error Handling Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status_code", [400, 404, 406, 429, 500, 503])
def test_http_errors_raise_api_error_without_fallback(status_code):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        return httpx.Response(status_code, json={"code": "INVALID_DATA"})

    settings = _staging_settings()
    req = ShippingEstimateRequest(pickup=_pickup(), dropoff=_dropoff(), service_group="BIKE")
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        with pytest.raises(AhaMoveApiError) as exc_info:
            AhaMoveShippingService(client, settings).estimate(req)
        assert exc_info.value.status_code == status_code


def test_timeout_network_and_malformed_json_errors():
    def timeout_h(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        raise httpx.ReadTimeout("timeout", request=request)

    def net_h(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        raise httpx.ConnectError("connect fail", request=request)

    def bad_json_h(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        return httpx.Response(200, content=b"not-json")

    settings = _staging_settings()
    req = ShippingEstimateRequest(pickup=_pickup(), dropoff=_dropoff(), service_group="BIKE")

    with AhaMoveClient(settings, transport=httpx.MockTransport(timeout_h), clock=lambda: 1000.0) as c1:
        with pytest.raises(AhaMoveTimeoutError):
            AhaMoveShippingService(c1, settings).estimate(req)

    with AhaMoveClient(settings, transport=httpx.MockTransport(net_h), clock=lambda: 1000.0) as c2:
        with pytest.raises(AhaMoveNetworkError):
            AhaMoveShippingService(c2, settings).estimate(req)

    with AhaMoveClient(settings, transport=httpx.MockTransport(bad_json_h), clock=lambda: 1000.0) as c3:
        with pytest.raises(AhaMoveInvalidResponseError):
            AhaMoveShippingService(c3, settings).estimate(req)


@pytest.mark.parametrize("pm", ["CASH", "BALANCE", "CASH_BY_RECIPIENT"])
def test_payment_method_accepts_official_values(pm):
    req = ShippingEstimateRequest(pickup=_pickup(), dropoff=_dropoff(), service_group="BIKE", payment_method=pm)
    assert req.payment_method == pm
    payload = req.to_ahamove_payload()
    assert payload["payment_method"] == pm


def test_payload_sends_exact_cash_by_recipient():
    captured: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        captured.append(json.loads(request.content))
        return httpx.Response(
            200,
            json=[{"service_id": "SGN-BIKE", "data": {"distance": 2.0, "duration": 600, "total_fee": 22000, "total_price": 22000}}],
        )

    settings = _staging_settings()
    req = ShippingEstimateRequest(
        pickup=_pickup(),
        dropoff=_dropoff(),
        service_group="BIKE",
        payment_method="CASH_BY_RECIPIENT",
        cod_amount=100000,
        item_value=100000,
    )
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        res = AhaMoveShippingService(client, settings).estimate(req)
    assert res.total_fee == 22000
    assert len(captured) == 1
    assert captured[0]["payment_method"] == "CASH_BY_RECIPIENT"


@pytest.mark.parametrize("bad_pm", ["INVALID", "", "cash", "COD", "MOCK_PREPAID", "CARD", None, 123])
def test_invalid_and_internal_payment_methods_rejected(bad_pm):
    with pytest.raises(AhaMoveShippingValidationError):
        ShippingEstimateRequest(
            pickup=_pickup(),
            dropoff=_dropoff(),
            service_group="BIKE",
            payment_method=bad_pm,  # type: ignore[arg-type]
        )


def test_cash_by_recipient_provider_rejection_has_no_fallback():
    estimate_calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt()})
        body = json.loads(request.content)
        estimate_calls.append(body["payment_method"])
        return httpx.Response(400, json={"code": "PAYMENT_METHOD_NOT_SUPPORTED"})

    settings = _staging_settings()
    req = ShippingEstimateRequest(
        pickup=_pickup(),
        dropoff=_dropoff(),
        service_group="BIKE",
        payment_method="CASH_BY_RECIPIENT",
    )
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        with pytest.raises(AhaMoveApiError) as exc_info:
            AhaMoveShippingService(client, settings).estimate(req)
        assert exc_info.value.status_code == 400
    assert estimate_calls == ["CASH_BY_RECIPIENT"]
