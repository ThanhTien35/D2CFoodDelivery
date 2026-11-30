from test_api import client, order_payload
from test_delivery import make_ready

def setup_delivery(client):
    order_id, _ = make_ready(client)
    response = client.post(f'/merchant/orders/{order_id}/call-shipper', json={})
    assert response.status_code == 200, response.text
    return order_id

def test_tracking_sequence_and_history(client):
    oid = setup_delivery(client)
    path = f'/mock-driver/orders/{oid}/advance'
    assert client.get(f'/orders/{oid}/tracking').json()['status'] == 'DRIVER_ASSIGNED'
    assert client.patch(path, json={'action':'deliver'}).status_code == 409
    for action, expected in [('arrive_pickup','AT_PICKUP'),('pickup','DELIVERING'),('deliver','DELIVERED')]:
        response = client.patch(path, json={'action':action})
        assert response.status_code == 200, response.text
        assert response.json()['status'] == expected
    assert len(client.get(f'/orders/{oid}/tracking').json()['events']) == 4
    assert client.get(f'/orders/{oid}').json()['status'] == 'DELIVERED'
    assert client.patch(path, json={'action':'deliver'}).status_code == 409

def test_rating_validations(client):
    oid = setup_delivery(client)
    url = f'/orders/{oid}/rating'
    payload = {'customer_id':'customer-demo','stars':5,'comment':'Ngon'}
    assert client.post(url, json=payload).status_code == 409
    assert client.post(url, json={**payload,'stars':6}).status_code == 422
    for action in ['arrive_pickup','pickup','deliver']:
        assert client.patch(f'/mock-driver/orders/{oid}/advance',json={'action':action}).status_code == 200
    assert client.post(url,json={**payload,'customer_id':'other'}).status_code == 403
    result = client.post(url,json=payload)
    assert result.status_code == 201, result.text
    assert result.json()['stars'] == 5
    assert client.post(url,json=payload).status_code == 409
    assert client.get(url,params={'customer_id':'customer-demo'}).status_code == 200

def test_reorder_snapshot_and_current_prices(client):
    response = client.post('/orders', json=order_payload(voucher_code=None))
    oid = response.json()['id']
    preview = client.get(f'/orders/{oid}/reorder', params={'customer_id':'customer-demo'})
    assert preview.status_code == 200, preview.text
    assert len(preview.json()['items']) == 2
    assert preview.json()['items'][0]['note'] != preview.json()['items'][1]['note']
    assert preview.json()['subtotal'] == 210000
    assert client.get(f'/orders/{oid}/reorder',params={'customer_id':'other'}).status_code == 403
    from app.models import Food
    from app.database import get_db
    session = next(iter(client.app.dependency_overrides[get_db]()))
    food = session.get(Food,1)
    food.base_price += 1000
    session.commit()
    session.close()
    updated = client.get(f'/orders/{oid}/reorder',params={'customer_id':'customer-demo'})
    assert updated.json()['subtotal'] == 213000

def test_missing_shipment_and_order(client):
    assert client.get('/orders/999999/tracking').status_code == 404
    assert client.get('/orders/999999/reorder',params={'customer_id':'customer-demo'}).status_code == 404
