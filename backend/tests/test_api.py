import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.config import load_settings
from app.database import Base, get_db
from app.main import app, get_provider_settings
from app.seed import seed_data

@pytest.fixture
def client():
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, expire_on_commit=False)
    with TestingSession() as db:
        seed_data(db)
    def override_db():
        with TestingSession() as db:
            yield db
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_provider_settings] = lambda: load_settings(env={'DELIVERY_PROVIDER_MODE': 'MOCK_TEST'})
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    engine.dispose()

def order_payload(**changes):
    payload = {
        'customer_id': 'customer-demo', 'customer_name': 'Khach Demo',
        'phone': '0912345678', 'address': '123 Duong Mau', 'zone_id': 'middle',
        'payment_method': 'COD', 'voucher_code': 'WELCOME10',
        'items': [
            {'food_id': 1, 'size_id': 2, 'topping_ids': [1], 'note': 'It cay', 'quantity': 2},
            {'food_id': 1, 'size_id': 2, 'topping_ids': [1], 'note': 'Khong hanh', 'quantity': 1},
        ],
    }
    payload.update(changes)
    return payload

def test_health_foods_vouchers_shipping(client):
    assert client.get('/health').json()['status'] == 'ok'
    assert len(client.get('/foods').json()) == 3
    assert client.get('/foods/999').status_code == 404
    assert len(client.get('/vouchers').json()) == 2
    assert client.get('/shipping/quote', params={'zone_id': 'far'}).json()['fee'] == 40000
    assert client.get('/shipping/quote', params={'zone_id': 'bad'}).status_code == 422

def test_checkout_preserves_separate_notes_and_server_prices(client):
    response = client.post('/orders', json=order_payload())
    assert response.status_code == 201, response.text
    order = response.json()
    assert order['subtotal'] == 210000
    assert order['discount'] == 21000
    assert order['shipping_fee'] == 25000
    assert order['total'] == 214000
    assert len(order['items']) == 2
    assert order['items'][0]['note'] != order['items'][1]['note']
    assert client.get(f"/orders/{order['id']}").status_code == 200
    assert len(client.get('/orders', params={'customer_id': 'customer-demo'}).json()) == 1
    assert client.get('/orders', params={'customer_id': 'other'}).json() == []

def test_reject_invalid_food_size_topping_and_voucher(client):
    bad_cases = [
        order_payload(items=[{'food_id': 999, 'size_id': 2, 'quantity': 1}]),
        order_payload(items=[{'food_id': 1, 'size_id': 3, 'quantity': 1}]),
        order_payload(items=[{'food_id': 1, 'size_id': 1, 'topping_ids': [3], 'quantity': 1}]),
        order_payload(items=[{'food_id': 1, 'size_id': 1, 'topping_ids': [1, 1], 'quantity': 1}]),
        order_payload(voucher_code='INVALID'),
        order_payload(voucher_code='SAVE20K', items=[{'food_id': 3, 'size_id': 5, 'quantity': 1}]),
    ]
    for payload in bad_cases:
        assert client.post('/orders', json=payload).status_code == 422
    assert client.get('/orders').json() == []

def test_merchant_transitions(client):
    order_id = client.post('/orders', json=order_payload(voucher_code=None)).json()['id']
    path = f'/merchant/orders/{order_id}/status'
    assert client.patch(path, json={'action': 'ready'}).status_code == 409
    for action, expected in [('accept', 'PREPARING'), ('ready', 'READY')]:
        response = client.patch(path, json={'action': action})
        assert response.status_code == 200
        assert response.json()['status'] == expected
    assert client.patch(path, json={'action': 'reject', 'reason': 'Het mon'}).status_code == 409

def test_legacy_confirmed_prepare_transition(client):
    from app.models import Order
    from app.database import get_db
    order_id = client.post('/orders', json=order_payload(voucher_code=None)).json()['id']
    test_db = next(app.dependency_overrides[get_db]())
    order = test_db.get(Order, order_id)
    order.status = 'CONFIRMED'
    test_db.commit()
    path = f'/merchant/orders/{order_id}/status'
    response = client.patch(path, json={'action': 'prepare'})
    assert response.status_code == 200
    assert response.json()['status'] == 'PREPARING'

def test_reject_prepaid_requires_reason(client):
    order_id = client.post('/orders', json=order_payload(payment_method='MOCK_PREPAID')).json()['id']
    path = f'/merchant/orders/{order_id}/status'
    assert client.patch(path, json={'action': 'reject'}).status_code == 422
    result = client.patch(path, json={'action': 'reject', 'reason': 'Het nguyen lieu'})
    assert result.status_code == 200
    assert result.json()['status'] == 'REFUNDED'
    assert result.json()['payment_status'] == 'REFUNDED_SIMULATED'
    assert result.json()['refund_status'] == 'SUCCEEDED'
    assert result.json()['rejection_reason'] == 'Het nguyen lieu'

    # Repeated refund action on already SUCCEEDED refund is idempotent (no second refund)
    refund_res = client.patch(path, json={'action': 'refund'})
    assert refund_res.status_code == 200
    assert refund_res.json()['status'] == 'REFUNDED'
    assert refund_res.json()['refund_status'] == 'SUCCEEDED'

def test_cod_reject_and_refund_blocked(client):
    order_id = client.post('/orders', json=order_payload(payment_method='COD')).json()['id']
    path = f'/merchant/orders/{order_id}/status'
    # COD reject without reason -> 422
    assert client.patch(path, json={'action': 'reject'}).status_code == 422
    # COD reject with reason -> REJECTED
    result = client.patch(path, json={'action': 'reject', 'reason': 'Quan qua tai'})
    assert result.status_code == 200
    assert result.json()['status'] == 'REJECTED'
    assert result.json()['rejection_reason'] == 'Quan qua tai'
    # COD refund -> 409 Conflict
    assert client.patch(path, json={'action': 'refund'}).status_code == 409
