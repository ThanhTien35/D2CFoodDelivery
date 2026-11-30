from test_api import client, order_payload

def test_food_create_edit_toggle(client):
    p = {'name':' Bánh mì ', 'category':'Ăn nhanh', 'emoji':'🥖', 'base_price':30000, 'available':True}
    r=client.post('/merchant/foods',json=p); assert r.status_code==201,r.text
    f=r.json(); assert f['name']=='Bánh mì' and len(f['sizes'])==1
    fid=f['id']; p['base_price']=35000
    assert client.put(f'/merchant/foods/{fid}',json=p).json()['base_price']==35000
    assert client.patch(f'/merchant/foods/{fid}/availability',json={'available':False}).json()['available'] is False
    assert client.post('/orders',json=order_payload(voucher_code=None,items=[{'food_id':fid,'size_id':f['sizes'][0]['id'],'quantity':1}])).status_code==422
    assert client.patch(f'/merchant/foods/{fid}/availability',json={'available':True}).status_code==200

def test_sizes_and_toppings(client):
    food=client.get('/foods/1').json()
    original=food['sizes'][0]['id']
    r=client.post('/merchant/foods/1/sizes',json={'name':'XL','extra_price':20000}); assert r.status_code==201,r.text
    sid=r.json()['id']; assert client.put(f'/merchant/sizes/{sid}',json={'name':'XXL','extra_price':30000}).status_code==200
    assert client.delete(f'/merchant/sizes/{sid}').status_code==204
    assert client.delete(f'/merchant/sizes/{original}').status_code==204
    last=client.get('/foods/1').json()['sizes'][0]['id']
    assert client.delete(f'/merchant/sizes/{last}').status_code==409
    r=client.post('/merchant/foods/1/toppings',json={'name':'Rau','price':5000}); assert r.status_code==201,r.text
    tid=r.json()['id']; assert client.put(f'/merchant/toppings/{tid}',json={'name':'Rau thêm','price':6000}).status_code==200
    assert client.delete(f'/merchant/toppings/{tid}').status_code==204

def test_voucher_lifecycle(client):
    p={'code':'TEST34','kind':'PERCENT','value':15,'min_subtotal':50000,'max_discount':10000,'expires_at':'2028-12-31T00:00:00','usage_limit':3}
    r=client.post('/merchant/vouchers',json=p); assert r.status_code==201,r.text
    assert client.post('/merchant/vouchers',json=p).status_code==409
    assert client.put('/merchant/vouchers/TEST34',json={k:v for k,v in p.items() if k!='code'}).status_code==200
    assert client.patch('/merchant/vouchers/TEST34/disable').status_code==200
    assert client.post('/orders',json=order_payload(voucher_code='TEST34')).status_code==422

def test_reject_bad_inputs(client):
    assert client.post('/merchant/foods',json={'name':' ','category':'X','base_price':100}).status_code==422
    assert client.post('/merchant/foods/999/sizes',json={'name':'M','extra_price':0}).status_code==404
    assert client.post('/merchant/foods/1/toppings',json={'name':'X','price':-1}).status_code==422
    assert client.post('/merchant/vouchers',json={'code':'BAD','kind':'PERCENT','value':150,'min_subtotal':0,'expires_at':'2028-12-31T00:00:00','usage_limit':1}).status_code==422
