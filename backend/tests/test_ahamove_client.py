import base64
import json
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
from app.config import (
    AHAMOVE_PRODUCTION_HOST,
    AHAMOVE_STAGING_HOST,
    AhaMoveConfigError,
    ProviderMode,
    load_settings,
)


def _make_jwt(exp: object = None, include_exp: bool = True) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    payload_dict: dict[str, object] = {"iss": "aha", "typ": "user"}
    if include_exp and exp is not None:
        payload_dict["exp"] = exp
    payload = (
        base64.urlsafe_b64encode(json.dumps(payload_dict).encode())
        .rstrip(b"=")
        .decode()
    )
    return f"{header}.{payload}.sig_placeholder"


def _make_raw_jwt(raw_payload_json: str) -> str:
    header = base64.urlsafe_b64encode(b'{"alg":"HS256","typ":"JWT"}').rstrip(b"=").decode()
    payload = base64.urlsafe_b64encode(raw_payload_json.encode()).rstrip(b"=").decode()
    return f"{header}.{payload}.sig_placeholder"


def _staging_env(**overrides: str) -> dict[str, str]:
    base = {
        "DELIVERY_PROVIDER_MODE": "AHAMOVE_STAGING",
        "AHAMOVE_API_KEY": "test_secret_api_key_value",
        "AHAMOVE_MOBILE": "84901234567",
    }
    base.update(overrides)
    return base


# ---------------------------------------------------------------------------
# Configuration & FIX-04 Production Safety Tests
# ---------------------------------------------------------------------------


def test_missing_provider_mode_raises():
    with pytest.raises(AhaMoveConfigError, match="DELIVERY_PROVIDER_MODE"):
        load_settings(env={})


@pytest.mark.parametrize("bad_mode", ["INVALID", "ahamove_staging", "PROD", "DEFAULT"])
def test_invalid_provider_mode_raises(bad_mode):
    with pytest.raises(AhaMoveConfigError, match="Invalid DELIVERY_PROVIDER_MODE"):
        load_settings(env={"DELIVERY_PROVIDER_MODE": bad_mode})


@pytest.mark.parametrize("mode", [ProviderMode.MOCK_TEST, ProviderMode.MOCK_DEMO])
def test_mock_mode_does_not_fallback_to_ahamove_client(mode):
    settings = load_settings(env={"DELIVERY_PROVIDER_MODE": mode.value})
    assert settings.ahamove_base_url is None
    with pytest.raises(AhaMoveConfigError, match="requires AHAMOVE_STAGING"):
        AhaMoveClient(settings)


@pytest.mark.parametrize("api_key", ["", "   "])
def test_missing_api_key_raises_on_client_init(api_key):
    settings = load_settings(env=_staging_env(AHAMOVE_API_KEY=api_key))
    with pytest.raises(AhaMoveConfigError, match="AHAMOVE_API_KEY"):
        AhaMoveClient(settings)


@pytest.mark.parametrize("mobile", ["", "12345", "84901", "abc", "+84901234567"])
def test_missing_or_invalid_mobile_raises_on_client_init(mobile):
    settings = load_settings(env=_staging_env(AHAMOVE_MOBILE=mobile))
    with pytest.raises(AhaMoveConfigError, match="AHAMOVE_MOBILE"):
        AhaMoveClient(settings)


@pytest.mark.parametrize("bad_timeout", ["0", "-5", "abc", "999", "nan"])
def test_invalid_timeout_raises(bad_timeout):
    with pytest.raises(AhaMoveConfigError, match="TIMEOUT"):
        load_settings(env=_staging_env(AHAMOVE_CONNECT_TIMEOUT_SECONDS=bad_timeout))


def test_invalid_store_coordinates_rejected():
    with pytest.raises(AhaMoveConfigError, match="STORE_PICKUP_LAT"):
        load_settings(env=_staging_env(STORE_PICKUP_LAT="95.0"))
    with pytest.raises(AhaMoveConfigError, match="STORE_PICKUP_LNG"):
        load_settings(env=_staging_env(STORE_PICKUP_LNG="181.0"))


def test_production_mode_requires_explicit_allow_flag():
    no_flag = load_settings(env=_staging_env(DELIVERY_PROVIDER_MODE="AHAMOVE_PRODUCTION"))
    with pytest.raises(AhaMoveConfigError, match="AHAMOVE_ALLOW_PRODUCTION"):
        AhaMoveClient(no_flag)

    false_flag = load_settings(
        env=_staging_env(
            DELIVERY_PROVIDER_MODE="AHAMOVE_PRODUCTION",
            AHAMOVE_ALLOW_PRODUCTION="false",
        )
    )
    with pytest.raises(AhaMoveConfigError, match="AHAMOVE_ALLOW_PRODUCTION"):
        AhaMoveClient(false_flag)


@pytest.mark.parametrize("bad_bool", ["maybe", "2", "truthy", "enabled"])
def test_invalid_allow_production_boolean_raises(bad_bool):
    with pytest.raises(AhaMoveConfigError, match="AHAMOVE_ALLOW_PRODUCTION"):
        load_settings(env=_staging_env(AHAMOVE_ALLOW_PRODUCTION=bad_bool))


def test_staging_works_when_allow_production_is_false():
    stg = load_settings(env=_staging_env(AHAMOVE_ALLOW_PRODUCTION="false"))
    assert stg.ahamove_base_url == AHAMOVE_STAGING_HOST

    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"token": _make_jwt(exp=2_000_000_000)})

    with AhaMoveClient(stg, transport=httpx.MockTransport(handler), clock=lambda: 1_000.0) as client:
        assert client.get_access_token()


def test_staging_and_production_hosts_via_mock_transport():
    stg = load_settings(env=_staging_env())
    assert stg.ahamove_base_url == AHAMOVE_STAGING_HOST

    prod = load_settings(
        env=_staging_env(
            DELIVERY_PROVIDER_MODE="AHAMOVE_PRODUCTION",
            AHAMOVE_ALLOW_PRODUCTION="true",
        )
    )
    assert prod.ahamove_base_url == AHAMOVE_PRODUCTION_HOST

    captured_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured_urls.append(str(request.url))
        return httpx.Response(200, json={"token": _make_jwt(exp=2_000_000_000)})

    with AhaMoveClient(prod, transport=httpx.MockTransport(handler), clock=lambda: 1_000.0) as client:
        client.get_access_token()

    assert captured_urls == [f"{AHAMOVE_PRODUCTION_HOST}/v3/accounts/token"]


# ---------------------------------------------------------------------------
# FIX-05 Environment File Verification Tests (tmp_path only)
# ---------------------------------------------------------------------------


def test_env_file_parsing_comments_quotes_and_precedence(tmp_path, monkeypatch):
    env_file = tmp_path / ".env.test"
    env_file.write_text(
        "# Comment line\n\n"
        "DELIVERY_PROVIDER_MODE='AHAMOVE_STAGING'\n"
        'AHAMOVE_API_KEY="quoted_key_from_file"\n'
        "AHAMOVE_MOBILE=84901234567\n"
        "AHAMOVE_ALLOW_PRODUCTION=false\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("AHAMOVE_API_KEY", "override_from_os_env")
    monkeypatch.delenv("DELIVERY_PROVIDER_MODE", raising=False)
    monkeypatch.delenv("AHAMOVE_MOBILE", raising=False)

    settings = load_settings(env_file=env_file)
    assert settings.provider_mode == ProviderMode.AHAMOVE_STAGING
    assert settings.ahamove_api_key == "override_from_os_env"
    assert settings.ahamove_mobile == "84901234567"
    assert settings.allow_production is False


def test_missing_env_file_does_not_fabricate_credentials(tmp_path, monkeypatch):
    monkeypatch.delenv("DELIVERY_PROVIDER_MODE", raising=False)
    monkeypatch.delenv("AHAMOVE_API_KEY", raising=False)
    with pytest.raises(AhaMoveConfigError, match="DELIVERY_PROVIDER_MODE"):
        load_settings(env_file=tmp_path / "does_not_exist.env")


def test_explicit_env_mapping_ignores_real_os_env(monkeypatch):
    monkeypatch.setenv("AHAMOVE_API_KEY", "real_os_secret_should_not_leak")
    settings = load_settings(env={"DELIVERY_PROVIDER_MODE": "MOCK_TEST"})
    assert settings.ahamove_api_key is None


# ---------------------------------------------------------------------------
# Authentication & FIX-06 Token Expiration Tests
# ---------------------------------------------------------------------------


def test_authentication_request_contract_and_token_parse():
    seen: list[tuple[str, str, dict]] = []
    expected_token = _make_jwt(exp=2_000_000_000)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, str(request.url), json.loads(request.content)))
        return httpx.Response(200, json={"token": expected_token, "refresh_token": "abc"})

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1_000.0) as client:
        token = client.get_access_token()

    assert token == expected_token
    assert len(seen) == 1
    method, url, body = seen[0]
    assert method == "POST"
    assert url == "https://partner-apistg.ahamove.com/v3/accounts/token"
    assert "/v3/v3/" not in url
    assert body == {"mobile": "84901234567", "api_key": "test_secret_api_key_value"}


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(200, json={}),
        httpx.Response(200, json={"token": ""}),
        httpx.Response(200, json={"token": "   "}),
        httpx.Response(200, json=["not-a-dict"]),
        httpx.Response(200, content=b"not-valid-json"),
    ],
)
def test_invalid_auth_responses_raise_invalid_response(response):
    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(lambda _: response)) as client:
        with pytest.raises(AhaMoveInvalidResponseError):
            client.get_access_token()


@pytest.mark.parametrize("exp_val", [999, 1000])
def test_expired_or_current_jwt_exp_rejected_and_not_cached(exp_val):
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"token": _make_jwt(exp=exp_val)})

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1000.0) as client:
        with pytest.raises(AhaMoveAuthError, match="expired"):
            client.get_access_token()
        assert client._access_token is None
        with pytest.raises(AhaMoveAuthError, match="expired"):
            client.get_access_token()
    assert calls == 2


@pytest.mark.parametrize(
    "bad_token",
    [
        _make_jwt(exp=True),
        _make_jwt(exp=False),
        _make_jwt(exp=1e20),
        _make_raw_jwt('{"exp": NaN}'),
        _make_raw_jwt('{"exp": Infinity}'),
        _make_raw_jwt("not-json"),
        _make_raw_jwt("[1,2,3]"),
        "part1.part2",
        "a..c",
    ],
)
def test_malformed_or_invalid_jwt_exp_raises_invalid_response(bad_token):
    settings = load_settings(env=_staging_env())
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"token": bad_token}))
    with AhaMoveClient(settings, transport=transport, clock=lambda: 1000.0) as client:
        with pytest.raises(AhaMoveInvalidResponseError):
            client.get_access_token()


def test_jwt_missing_exp_uses_conservative_ttl():
    now = 1000.0
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"token": _make_jwt(include_exp=False)})

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: now) as client:
        t1 = client.get_access_token()
        assert client.get_access_token() == t1
        assert calls == 1

        now += 3550.0  # past 3600 - 60 buffer
        client.get_access_token()
        assert calls == 2


# ---------------------------------------------------------------------------
# FIX-01 Sensitive Error Information & Error Status Coverage
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status_code", [401, 403])
def test_auth_401_403_raise_auth_error(status_code):
    settings = load_settings(env=_staging_env())
    transport = httpx.MockTransport(
        lambda _: httpx.Response(status_code, json={"code": "NOT_AUTHORIZED"})
    )
    with AhaMoveClient(settings, transport=transport) as client:
        with pytest.raises(AhaMoveAuthError, match=str(status_code)):
            client.get_access_token()


@pytest.mark.parametrize("status_code", [400, 403, 404, 406, 429, 500, 503])
def test_authenticated_request_error_statuses_raise_api_error(status_code):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt(exp=2_000_000_000)})
        return httpx.Response(status_code, json={"code": "BAD_REQUEST"})

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1_000.0) as client:
        with pytest.raises(AhaMoveApiError) as exc_info:
            client.request("GET", "/v3/orders/sample", idempotent=True)
        assert exc_info.value.status_code == status_code


def test_error_redaction_blocks_leaking_secrets_and_pii():
    fake_key = "TEST_API_KEY_999"
    fake_token = _make_jwt(exp=2_000_000_000)
    fake_mobile = "84901234567"

    payloads = [
        {"message": f"Invalid key {fake_key}"},
        {"detail": f"Bearer {fake_token}"},
        {"error": f"User {fake_mobile} failed"},
        {"code": f"ERR_{fake_key}_{fake_token}"},
        {"nested": {"api_key": fake_key, "mobile": fake_mobile, "token": fake_token}},
    ]

    settings = load_settings(env=_staging_env(AHAMOVE_API_KEY=fake_key, AHAMOVE_MOBILE=fake_mobile))
    for body in payloads:
        transport = httpx.MockTransport(lambda _, b=body: httpx.Response(400, json=b))
        with AhaMoveClient(settings, transport=transport) as client:
            with pytest.raises(AhaMoveApiError) as exc_info:
                client.get_access_token()
            err_str = str(exc_info.value)
            err_repr = repr(exc_info.value)
            for secret in (fake_key, fake_token, fake_mobile, "Bearer"):
                assert secret not in err_str
                assert secret not in err_repr

    # Non-JSON and oversized response
    long_text = f"raw {fake_key} " + ("X" * 5000)
    transport = httpx.MockTransport(lambda _: httpx.Response(502, content=long_text.encode()))
    with AhaMoveClient(settings, transport=transport) as client:
        with pytest.raises(AhaMoveApiError) as exc_info:
            client.get_access_token()
        assert fake_key not in str(exc_info.value)
        assert len(str(exc_info.value)) < 200


def test_timeout_and_connection_errors():
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    def network_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(timeout_handler)) as client:
        with pytest.raises(AhaMoveTimeoutError):
            client.get_access_token()

    with AhaMoveClient(settings, transport=httpx.MockTransport(network_handler)) as client:
        with pytest.raises(AhaMoveNetworkError):
            client.get_access_token()


# ---------------------------------------------------------------------------
# FIX-02 HTTP Security Guardrails & FIX-03 Safe Retry Policy Tests
# ---------------------------------------------------------------------------


def test_follow_redirects_cannot_be_overridden_and_trust_env_disabled():
    settings = load_settings(env=_staging_env())
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={"token": _make_jwt(exp=2_000_000_000)}))
    with AhaMoveClient(settings, transport=transport, clock=lambda: 1_000.0) as client:
        assert client._client.trust_env is False
        with pytest.raises(TypeError):
            client.request("GET", "/v3/orders/1", follow_redirects=True)  # type: ignore[call-arg]


@pytest.mark.parametrize("forbidden_header", ["Authorization", "authorization", "Host", "host"])
def test_caller_cannot_override_authorization_or_host_headers(forbidden_header):
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"token": _make_jwt(exp=2_000_000_000)})

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1_000.0) as client:
        with pytest.raises(AhaMoveAuthError, match="security header"):
            client.request("GET", "/v3/orders/1", headers={forbidden_header: "spoofed"})
    assert calls == 0


@pytest.mark.parametrize(
    "bad_path",
    [
        "https://evil.example/v3/orders",
        "http://partner-apistg.ahamove.com/v3/orders",
        "//evil.example/v3/orders",
        "v3/orders",
        "/v3/../evil",
        "/v3/orders\r\nHost: evil",
        "/v3/orders\\evil",
    ],
)
def test_external_or_malformed_paths_rejected_without_sending_requests(bad_path):
    calls = 0

    def handler(_: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        return httpx.Response(200, json={"token": _make_jwt(exp=2_000_000_000)})

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1_000.0) as client:
        with pytest.raises(AhaMoveAuthError):
            client.request("GET", bad_path, idempotent=True)
    assert calls == 0


def test_redirect_blocked_and_no_unexpected_requests():
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": _make_jwt(exp=2_000_000_000)})
        return httpx.Response(302, headers={"Location": "https://evil.example/steal"})

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1_000.0) as client:
        with pytest.raises(AhaMoveApiError) as exc_info:
            client.request("GET", "/v3/orders/sample", idempotent=True)
        assert exc_info.value.status_code == 302
        assert calls == 2


def test_token_cache_reused_and_refreshed_near_expiry():
    now = 1_000.0
    auth_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls
        if request.url.path == "/v3/accounts/token":
            auth_calls += 1
            return httpx.Response(200, json={"token": _make_jwt(exp=int(now + 120))})
        return httpx.Response(200, json={"ok": True})

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: now) as client:
        t1 = client.get_access_token()
        t2 = client.get_access_token()
        assert t1 == t2
        assert auth_calls == 1

        now = 1_070.0
        t3 = client.get_access_token()
        assert t3 != t1
        assert auth_calls == 2


def test_get_401_then_200_retries_once():
    auth_calls = 0
    get_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls, get_calls
        if request.url.path == "/v3/accounts/token":
            auth_calls += 1
            return httpx.Response(200, json={"token": _make_jwt(exp=2_000_000_000)})
        get_calls += 1
        if get_calls == 1:
            return httpx.Response(401, json={"code": "NOT_AUTHORIZED"})
        return httpx.Response(200, json={"status": "ok"})

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1_000.0) as client:
        resp = client.request("GET", "/v3/orders/sample", idempotent=True)
        assert resp.status_code == 200
        assert auth_calls == 2
        assert get_calls == 2


def test_get_401_then_401_stops_after_one_retry():
    auth_calls = 0
    get_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls, get_calls
        if request.url.path == "/v3/accounts/token":
            auth_calls += 1
            return httpx.Response(200, json={"token": _make_jwt(exp=2_000_000_000)})
        get_calls += 1
        return httpx.Response(401, json={"code": "NOT_AUTHORIZED"})

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1_000.0) as client:
        with pytest.raises(AhaMoveAuthError):
            client.request("GET", "/v3/orders/sample", idempotent=True)
        assert auth_calls == 2
        assert get_calls == 2


@pytest.mark.parametrize("idempotent_flag", [False, True])
def test_post_orders_never_retries_on_401(idempotent_flag):
    auth_calls = 0
    post_calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal auth_calls, post_calls
        if request.url.path == "/v3/accounts/token":
            auth_calls += 1
            return httpx.Response(200, json={"token": _make_jwt(exp=2_000_000_000)})
        post_calls += 1
        return httpx.Response(401, json={"code": "NOT_AUTHORIZED"})

    settings = load_settings(env=_staging_env())
    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1_000.0) as client:
        with pytest.raises(AhaMoveAuthError):
            client.request("POST", "/v3/orders", idempotent=idempotent_flag, json={"test": 1})
        assert auth_calls == 1
        assert post_calls == 1


def test_secrets_never_appear_in_repr_or_exceptions():
    secret_key = "SUPER_SECRET_KEY_DO_NOT_LEAK"
    secret_token = _make_jwt(exp=2_000_000_000)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v3/accounts/token":
            return httpx.Response(200, json={"token": secret_token})
        return httpx.Response(500, json={"message": f"internal error {secret_key}"})

    settings = load_settings(env=_staging_env(AHAMOVE_API_KEY=secret_key))
    assert secret_key not in repr(settings)

    with AhaMoveClient(settings, transport=httpx.MockTransport(handler), clock=lambda: 1_000.0) as client:
        assert secret_key not in repr(client)
        token = client.get_access_token()
        assert token == secret_token
        assert secret_token not in repr(client)
        with pytest.raises(AhaMoveApiError) as exc_info:
            client.request("GET", "/v3/orders/fail", idempotent=False)
        assert secret_key not in str(exc_info.value)
        assert secret_token not in str(exc_info.value)
