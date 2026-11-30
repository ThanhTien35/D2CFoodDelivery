from contextlib import contextmanager
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from app.database import SessionLocal, get_db
from app.main import app
from app.store_models import StoreSettings
from app.store_routes import evaluate, sync_expired_busy, TZ
from test_api import client, order_payload

ALL = {str(i): {'open': '00:00', 'close': '23:59'} for i in range(7)}

@contextmanager
def get_isolated_db():
    override = app.dependency_overrides.get(get_db)
    if override:
        gen = override()
        db = next(gen)
        try:
            yield db
        finally:
            try:
                next(gen)
            except StopIteration:
                pass
    else:
        with SessionLocal() as db:
            yield db

def test_default_open_and_checkout(client):
    s = client.get('/store/status')
    assert s.status_code == 200
    assert s.json()['timezone'] == 'Asia/Ho_Chi_Minh'
    assert s.json()['is_accepting_orders'] is True
    assert client.post('/orders', json=order_payload(voucher_code=None)).status_code == 201

def test_busy_and_closed_block_checkout(client):
    for status in ('BUSY', 'CLOSED'):
        payload = {'status': status, 'weekly_hours': ALL}
        if status == 'BUSY':
            payload['busy_duration_minutes'] = 30
        r = client.put('/merchant/store/settings', json=payload)
        assert r.status_code == 200, r.text
        assert r.json()['is_accepting_orders'] is False
        assert client.post('/orders', json=order_payload(voucher_code=None)).status_code == 409
    client.put('/merchant/store/settings', json={'status': 'OPEN', 'weekly_hours': ALL})
    assert client.post('/orders', json=order_payload(voucher_code=None)).status_code == 201

def test_weekly_schedule_and_validation(client):
    today = str(datetime.now(TZ).weekday())
    closed = dict(ALL)
    closed[today] = None
    r = client.put('/merchant/store/settings', json={'status': 'OPEN', 'weekly_hours': closed})
    assert r.status_code == 200, r.text
    assert client.get('/store/status').json()['is_accepting_orders'] is False
    assert client.post('/orders', json=order_payload(voucher_code=None)).status_code == 409
    assert client.put('/merchant/store/settings', json={'status': 'OPEN', 'weekly_hours': {'0': ALL['0']}}).status_code == 422
    assert client.put('/merchant/store/settings', json={'status': 'OPEN', 'weekly_hours': {**ALL, '0': {'open': '20:00', 'close': '08:00'}}}).status_code == 422
    client.put('/merchant/store/settings', json={'status': 'OPEN', 'weekly_hours': ALL})

def test_special_closure(client):
    day = datetime.now(TZ).date().isoformat()
    r = client.post('/merchant/store/closures', json={'date': day})
    assert r.status_code == 200, r.text
    assert client.get('/store/status').json()['is_accepting_orders'] is False
    assert client.post('/orders', json=order_payload(voucher_code=None)).status_code == 409
    assert client.delete(f'/merchant/store/closures/{day}').status_code == 200
    assert client.get('/store/status').json()['is_accepting_orders'] is True
    assert client.delete(f'/merchant/store/closures/{day}').status_code == 404
    assert client.post('/merchant/store/closures', json={'date': '2026-02-30'}).status_code == 422

# --- 16 MANDATORY PHASE 3 TEST CASES ---

def test_busy_durations_15_30_60_1440(client):
    # Tests 1, 2, 3, 4: BUSY 15, 30, 60, 1440
    for minutes in (15, 30, 60, 1440):
        r = client.put('/merchant/store/settings', json={
            'status': 'BUSY',
            'weekly_hours': ALL,
            'busy_duration_minutes': minutes
        })
        assert r.status_code == 200
        data = r.json()
        assert data['status'] == 'BUSY'
        assert data['is_accepting_orders'] is False
        assert data['busy_until'] is not None
        until = datetime.fromisoformat(data['busy_until'])
        now = datetime.fromisoformat(data['local_time'])
        diff_minutes = (until - now).total_seconds() / 60
        assert abs(diff_minutes - minutes) < 0.5
    client.put('/merchant/store/settings', json={'status': 'OPEN', 'weekly_hours': ALL})

def test_busy_missing_duration_returns_422(client):
    # Test 5: BUSY thiếu duration trả về 422
    r = client.put('/merchant/store/settings', json={'status': 'BUSY', 'weekly_hours': ALL})
    assert r.status_code == 422

def test_busy_invalid_duration_returns_422(client):
    # Test 6: BUSY duration không hợp lệ trả về 422
    for invalid in (10, 45, 120, -1, 0, 9999):
        r = client.put('/merchant/store/settings', json={
            'status': 'BUSY',
            'weekly_hours': ALL,
            'busy_duration_minutes': invalid
        })
        assert r.status_code == 422

def test_busy_null_busy_until_does_not_auto_open():
    # Test 7: BUSY cũ có busy_until = NULL không tự mở
    settings = StoreSettings(id=1, status='BUSY', busy_until=None, weekly_hours=ALL, closed_dates=[])
    now = datetime.now(TZ)
    expired = sync_expired_busy(settings, now)
    assert expired is False
    assert settings.status == 'BUSY'
    out = evaluate(settings, now)
    assert out.status == 'BUSY'
    assert out.is_accepting_orders is False
    assert out.reason == 'Cửa hàng đang quá tải, tạm ngừng nhận đơn'

def test_busy_malformed_timestamp_does_not_auto_open():
    # Test 8: Timestamp lỗi định dạng không tự mở (fail-safe)
    for bad_ts in ('invalid-time', '2026-99-99T99:99:99', 'not-a-date'):
        settings = StoreSettings(id=1, status='BUSY', busy_until=bad_ts, weekly_hours=ALL, closed_dates=[])
        now = datetime.now(TZ)
        expired = sync_expired_busy(settings, now)
        assert expired is False
        assert settings.status == 'BUSY'
        out = evaluate(settings, now)
        assert out.status == 'BUSY'
        assert out.is_accepting_orders is False

def test_busy_expired_in_operating_hours():
    # Test 9: BUSY hết hạn trong giờ hoạt động
    now = datetime.now(TZ)
    past = (now - timedelta(minutes=10)).isoformat()
    settings = StoreSettings(id=1, status='BUSY', busy_until=past, weekly_hours=ALL, closed_dates=[])
    expired = sync_expired_busy(settings, now)
    assert expired is True
    assert settings.status == 'OPEN'
    assert settings.busy_until is None
    out = evaluate(settings, now)
    assert out.status == 'OPEN'
    assert out.is_accepting_orders is True
    assert out.reason == 'Đang nhận đơn'

def test_busy_expired_outside_operating_hours():
    # Test 10: BUSY hết hạn ngoài giờ hoạt động
    now = datetime(2026, 11, 22, 12, 0, tzinfo=TZ)
    past = (now - timedelta(minutes=10)).isoformat()
    outside_hours = {str(i): {'open': '00:00', 'close': '01:00'} for i in range(7)}
    settings = StoreSettings(id=1, status='BUSY', busy_until=past, weekly_hours=outside_hours, closed_dates=[])
    expired = sync_expired_busy(settings, now)
    assert expired is True
    assert settings.status == 'OPEN'
    out = evaluate(settings, now)
    assert out.status == 'OPEN'
    assert out.is_accepting_orders is False
    assert out.reason == 'Ngoài giờ hoạt động'

def test_busy_expired_on_special_closure():
    # Test 11: BUSY hết hạn vào ngày nghỉ đặc biệt
    now = datetime.now(TZ)
    past = (now - timedelta(minutes=10)).isoformat()
    today = now.date().isoformat()
    settings = StoreSettings(id=1, status='BUSY', busy_until=past, weekly_hours=ALL, closed_dates=[today])
    expired = sync_expired_busy(settings, now)
    assert expired is True
    assert settings.status == 'OPEN'
    out = evaluate(settings, now)
    assert out.status == 'OPEN'
    assert out.is_accepting_orders is False
    assert out.reason == 'Cửa hàng nghỉ theo lịch đặc biệt'

def test_switch_busy_to_open_clears_busy_until(client):
    # Test 12: Chuyển BUSY sang OPEN xóa busy_until
    r = client.put('/merchant/store/settings', json={'status': 'BUSY', 'weekly_hours': ALL, 'busy_duration_minutes': 30})
    assert r.json()['busy_until'] is not None
    r2 = client.put('/merchant/store/settings', json={'status': 'OPEN', 'weekly_hours': ALL})
    assert r2.status_code == 200
    assert r2.json()['status'] == 'OPEN'
    assert r2.json()['busy_until'] is None

def test_switch_busy_to_closed_clears_busy_until(client):
    # Test 13: Chuyển BUSY sang CLOSED xóa busy_until
    r = client.put('/merchant/store/settings', json={'status': 'BUSY', 'weekly_hours': ALL, 'busy_duration_minutes': 30})
    assert r.json()['busy_until'] is not None
    r2 = client.put('/merchant/store/settings', json={'status': 'CLOSED', 'weekly_hours': ALL})
    assert r2.status_code == 200
    assert r2.json()['status'] == 'CLOSED'
    assert r2.json()['busy_until'] is None
    client.put('/merchant/store/settings', json={'status': 'OPEN', 'weekly_hours': ALL})

def test_select_busy_again_recalculates_busy_until(client):
    # Test 14: Chọn BUSY lần nữa tính lại thời hạn mới
    r1 = client.put('/merchant/store/settings', json={'status': 'BUSY', 'weekly_hours': ALL, 'busy_duration_minutes': 15})
    until1 = r1.json()['busy_until']
    r2 = client.put('/merchant/store/settings', json={'status': 'BUSY', 'weekly_hours': ALL, 'busy_duration_minutes': 60})
    until2 = r2.json()['busy_until']
    assert until2 > until1
    client.put('/merchant/store/settings', json={'status': 'OPEN', 'weekly_hours': ALL})

def test_place_order_fails_after_busy_expired_rolls_back_open_state(client):
    # Test 15: POST /orders thất bại sau khi phát hiện BUSY hết hạn: database không lưu trạng thái OPEN dở dang
    today = datetime.now(TZ).date().isoformat()
    client.put('/merchant/store/settings', json={'status': 'BUSY', 'weekly_hours': ALL, 'busy_duration_minutes': 15})
    client.post('/merchant/store/closures', json={'date': today})

    # Set BUSY with expired busy_until in test DB
    past = (datetime.now(TZ) - timedelta(minutes=10)).isoformat()
    with get_isolated_db() as db:
        st = db.get(StoreSettings, 1)
        st.status = 'BUSY'
        st.busy_until = past
        db.commit()

    # Place order fails with 409
    res = client.post('/orders', json=order_payload(voucher_code=None))
    assert res.status_code == 409
    assert res.json()['detail'] == 'Cửa hàng nghỉ theo lịch đặc biệt'

    # Verify that in database, store_settings has NOT been committed as OPEN
    with get_isolated_db() as db:
        st = db.get(StoreSettings, 1)
        assert st.status == 'BUSY'
        assert st.busy_until == past

    # Cleanup closure
    client.delete(f'/merchant/store/closures/{today}')
    client.put('/merchant/store/settings', json={'status': 'OPEN', 'weekly_hours': ALL})

def test_place_order_succeeds_after_busy_expired_commits_together(client):
    # Test 16: POST /orders thành công sau khi BUSY hết hạn: trạng thái cửa hàng và đơn hàng được commit cùng transaction
    client.put('/merchant/store/settings', json={'status': 'BUSY', 'weekly_hours': ALL, 'busy_duration_minutes': 15})
    past = (datetime.now(TZ) - timedelta(minutes=10)).isoformat()
    with get_isolated_db() as db:
        st = db.get(StoreSettings, 1)
        st.status = 'BUSY'
        st.busy_until = past
        st.weekly_hours = ALL
        st.closed_dates = []
        db.commit()

    # Place order should succeed with 201
    res = client.post('/orders', json=order_payload(voucher_code=None))
    assert res.status_code == 201
    order_id = res.json()['id']

    # Verify database: store_settings is committed OPEN and order exists
    with get_isolated_db() as db:
        st = db.get(StoreSettings, 1)
        assert st.status == 'OPEN'
        assert st.busy_until is None
        from app.models import Order
        order = db.get(Order, order_id)
        assert order is not None
        assert order.status == 'PENDING'

def test_add_closure_syncs_expired_busy_immediately(client):
    # BUSY het han khi them ngay nghi: DB phai duoc dong bo ngay, status = OPEN, busy_until = None
    client.put('/merchant/store/settings', json={'status': 'BUSY', 'weekly_hours': ALL, 'busy_duration_minutes': 15})
    past = (datetime.now(TZ) - timedelta(minutes=10)).isoformat()
    with get_isolated_db() as db:
        st = db.get(StoreSettings, 1)
        st.status = 'BUSY'
        st.busy_until = past
        db.commit()

    test_date = '2026-12-25'
    r = client.post('/merchant/store/closures', json={'date': test_date})
    assert r.status_code == 200
    data = r.json()
    assert data['status'] == 'OPEN'
    assert data['busy_until'] is None
    assert test_date in data['closed_dates']

    # Kiem tra truc tiep trong DB
    with get_isolated_db() as db:
        st = db.get(StoreSettings, 1)
        assert st.status == 'OPEN'
        assert st.busy_until is None
        assert test_date in (st.closed_dates or [])

    # Cleanup
    client.delete(f'/merchant/store/closures/{test_date}')

def test_remove_closure_syncs_expired_busy_immediately(client):
    # BUSY het han khi xoa ngay nghi: DB phai duoc dong bo ngay, status = OPEN, busy_until = None
    test_date = '2026-12-31'
    client.post('/merchant/store/closures', json={'date': test_date})
    client.put('/merchant/store/settings', json={'status': 'BUSY', 'weekly_hours': ALL, 'busy_duration_minutes': 15})
    past = (datetime.now(TZ) - timedelta(minutes=10)).isoformat()
    with get_isolated_db() as db:
        st = db.get(StoreSettings, 1)
        st.status = 'BUSY'
        st.busy_until = past
        db.commit()

    r = client.delete(f'/merchant/store/closures/{test_date}')
    assert r.status_code == 200
    data = r.json()
    assert data['status'] == 'OPEN'
    assert data['busy_until'] is None
    assert test_date not in data['closed_dates']

    # Kiem tra truc tiep trong DB
    with get_isolated_db() as db:
        st = db.get(StoreSettings, 1)
        assert st.status == 'OPEN'
        assert st.busy_until is None
        assert test_date not in (st.closed_dates or [])

def test_closure_ops_retain_unexpired_busy(client):
    # BUSY chua het han khong bi tu dong chuyen OPEN khi them hoac xoa ngay nghi
    r = client.put('/merchant/store/settings', json={'status': 'BUSY', 'weekly_hours': ALL, 'busy_duration_minutes': 30})
    busy_until = r.json()['busy_until']
    assert busy_until is not None

    test_date = '2026-11-30'
    # Them ngay nghi
    r_add = client.post('/merchant/store/closures', json={'date': test_date})
    assert r_add.status_code == 200
    assert r_add.json()['status'] == 'BUSY'
    assert r_add.json()['busy_until'] == busy_until
    with get_isolated_db() as db:
        st = db.get(StoreSettings, 1)
        assert st.status == 'BUSY'
        assert st.busy_until == busy_until

    # Xoa ngay nghi
    r_del = client.delete(f'/merchant/store/closures/{test_date}')
    assert r_del.status_code == 200
    assert r_del.json()['status'] == 'BUSY'
    assert r_del.json()['busy_until'] == busy_until
    with get_isolated_db() as db:
        st = db.get(StoreSettings, 1)
        assert st.status == 'BUSY'
        assert st.busy_until == busy_until

    # Reset ve OPEN
    client.put('/merchant/store/settings', json={'status': 'OPEN', 'weekly_hours': ALL})
