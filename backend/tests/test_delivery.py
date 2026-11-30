from test_api import client, order_payload


def make_ready(client, payment='COD'):
    payload = order_payload(voucher_code=None)
    payload['payment_method'] = payment
    order = client.post('/orders', json=payload)
    assert order.status_code == 201, order.text
    order_id = order.json()['id']
    for action in ('accept', 'prepare', 'ready'):
        result = client.patch(f'/merchant/orders/{order_id}/status', json={'action': action})
        assert result.status_code == 200, result.text
    return order_id, order.json()


def test_call_shipper_cod_and_idempotency(client):
    order_id, order = make_ready(client)
    path = f'/merchant/orders/{order_id}/call-shipper'
    response = client.post(path, json={'delivery_note': 'Goi truoc khi den'})
    assert response.status_code == 200, response.text
    shipment = response.json()
    assert shipment['cod_amount'] == order['total']
    assert shipment['recipient_address'] == order['address']
    assert shipment['delivery_note'] == 'Goi truoc khi den'
    assert shipment['driver_name'] and shipment['driver_phone'] and shipment['driver_plate']
    assert client.post(path, json={'delivery_note': 'Khac'}).json()['id'] == shipment['id']
    assert client.get(f'/orders/{order_id}/shipment').json()['id'] == shipment['id']
    assert client.get(f'/orders/{order_id}').json()['status'] == 'DRIVER_ASSIGNED'
    assert len([s for s in client.get('/merchant/shipments').json() if s['order_id'] == order_id]) == 1


def test_call_shipper_prepaid_cod_zero(client):
    order_id, _ = make_ready(client, 'MOCK_PREPAID')
    result = client.post(f'/merchant/orders/{order_id}/call-shipper', json={})
    assert result.status_code == 200
    assert result.json()['cod_amount'] == 0


def test_call_shipper_requires_ready_and_missing_order(client):
    response = client.post('/orders', json=order_payload(voucher_code=None))
    order_id = response.json()['id']
    assert client.post(f'/merchant/orders/{order_id}/call-shipper', json={}).status_code == 409
    assert client.get(f'/orders/{order_id}/shipment').status_code == 404
    assert client.post('/merchant/orders/999999/call-shipper', json={}).status_code == 404


def test_delivery_note_validation(client):
    order_id, _ = make_ready(client)
    result = client.post(f'/merchant/orders/{order_id}/call-shipper', json={'delivery_note': 'x' * 501})
    assert result.status_code == 422
