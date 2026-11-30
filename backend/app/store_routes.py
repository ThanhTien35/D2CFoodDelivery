from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from . import database as database_module
from .database import get_db
from .store_models import StoreSettings
from .store_schemas import StoreWrite, StoreOut, ClosureWrite, CustomHoursWrite

router = APIRouter(tags=['Store Operations (DEMO - NO AUTH)'])
TZ = ZoneInfo('Asia/Ho_Chi_Minh')

def default_hours():
    return {str(i): {'open': '00:00', 'close': '23:59'} for i in range(7)}

def ensure_busy_until_column(target_engine=None):
    """Idempotent migration: adds busy_until column to store_settings table if missing."""
    eng = target_engine or database_module.engine
    with eng.connect() as conn:
        cursor = conn.exec_driver_sql("PRAGMA table_info(store_settings)").fetchall()
        col_names = [row[1] for row in cursor]
        if 'busy_until' not in col_names:
            try:
                conn.exec_driver_sql("ALTER TABLE store_settings ADD COLUMN busy_until VARCHAR(40) DEFAULT NULL")
                conn.commit()
            except Exception as e:
                raise RuntimeError(f"Migration busy_until failed: {e}") from e


def ensure_custom_hours_column(target_engine=None):
    """Idempotent migration: adds custom_hours JSON column to store_settings table if missing."""
    eng = target_engine or database_module.engine
    with eng.connect() as conn:
        cursor = conn.exec_driver_sql("PRAGMA table_info(store_settings)").fetchall()
        if not cursor:
            return
        col_names = [row[1] for row in cursor]
        if 'custom_hours' not in col_names:
            try:
                conn.exec_driver_sql("ALTER TABLE store_settings ADD COLUMN custom_hours JSON DEFAULT '{}'")
                conn.commit()
            except Exception as e:
                raise RuntimeError(f"Migration custom_hours failed: {e}") from e

def sync_expired_busy(settings: StoreSettings, now: datetime | None = None) -> bool:
    """
    Mutates settings in-session if BUSY status has expired.
    Does NOT commit to database.
    Returns True if an expiration occurred, False otherwise.
    """
    if settings.status != 'BUSY':
        return False
    if not settings.busy_until:
        return False
    now = now or datetime.now(TZ)
    try:
        until = datetime.fromisoformat(settings.busy_until)
        if until.tzinfo is None:
            until = until.replace(tzinfo=TZ)
    except (ValueError, TypeError):
        return False
    if now >= until:
        settings.status = 'OPEN'
        settings.busy_until = None
        return True
    return False

def get_settings(db: Session) -> StoreSettings:
    settings = db.get(StoreSettings, 1)
    if settings is None:
        settings = StoreSettings(id=1, status='OPEN', busy_until=None, weekly_hours=default_hours(), closed_dates=[], custom_hours={})
        db.add(settings)
        db.commit()
        db.refresh(settings)
    elif settings.custom_hours is None:
        settings.custom_hours = {}
    return settings

def evaluate(settings: StoreSettings, now: datetime | None = None) -> StoreOut:
    now = now or datetime.now(TZ)
    local_date = now.date().isoformat()
    custom_hours = settings.custom_hours or {}
    interval = custom_hours.get(local_date) or (settings.weekly_hours or {}).get(str(now.weekday()))
    local_time = now.strftime('%H:%M')

    status = settings.status
    busy_until = settings.busy_until
    if status == 'BUSY' and busy_until:
        try:
            until = datetime.fromisoformat(busy_until)
            if until.tzinfo is None:
                until = until.replace(tzinfo=TZ)
            if now >= until:
                status = 'OPEN'
                busy_until = None
        except (ValueError, TypeError):
            pass

    if status == 'CLOSED':
        reason = 'Cửa hàng đang đóng cửa'
    elif status == 'BUSY':
        reason = 'Cửa hàng đang quá tải, tạm ngừng nhận đơn'
    elif local_date in (settings.closed_dates or []):
        reason = 'Cửa hàng nghỉ theo lịch đặc biệt'
    elif not interval or not (interval['open'] <= local_time < interval['close']):
        reason = 'Ngoài giờ hoạt động'
    else:
        reason = 'Đang nhận đơn'

    return StoreOut(
        status=status,
        busy_until=busy_until,
        weekly_hours=settings.weekly_hours,
        closed_dates=settings.closed_dates or [],
        custom_hours=custom_hours,
        is_accepting_orders=reason == 'Đang nhận đơn',
        reason=reason,
        timezone='Asia/Ho_Chi_Minh',
        local_time=now.isoformat()
    )

@router.get('/store/status', response_model=StoreOut)
def store_status(db: Session = Depends(get_db)):
    settings = get_settings(db)
    now = datetime.now(TZ)
    if sync_expired_busy(settings, now):
        db.commit()
        db.refresh(settings)
    return evaluate(settings, now)

@router.get('/merchant/store/settings', response_model=StoreOut)
def merchant_settings(db: Session = Depends(get_db)):
    settings = get_settings(db)
    now = datetime.now(TZ)
    if sync_expired_busy(settings, now):
        db.commit()
        db.refresh(settings)
    return evaluate(settings, now)

@router.put('/merchant/store/settings', response_model=StoreOut)
def update_settings(payload: StoreWrite, db: Session = Depends(get_db)):
    settings = get_settings(db)
    now = datetime.now(TZ)
    settings.status = payload.status
    if payload.status == 'BUSY':
        settings.busy_until = (now + timedelta(minutes=payload.busy_duration_minutes)).isoformat()
    else:
        settings.busy_until = None
    settings.weekly_hours = {day: (hours.model_dump() if hours else None)
                             for day, hours in payload.weekly_hours.items()}
    if payload.custom_hours is not None:
        settings.custom_hours = {d: hours.model_dump() for d, hours in sorted(payload.custom_hours.items())}
    db.commit()
    db.refresh(settings)
    return evaluate(settings, now)

@router.post('/merchant/store/closures', response_model=StoreOut)
def add_closure(payload: ClosureWrite, db: Session = Depends(get_db)):
    settings = get_settings(db)
    now = datetime.now(TZ)
    sync_expired_busy(settings, now)
    settings.closed_dates = sorted(set((settings.closed_dates or []) + [payload.date]))
    db.commit()
    db.refresh(settings)
    return evaluate(settings, now)

@router.delete('/merchant/store/closures/{day}', response_model=StoreOut)
def remove_closure(day: str, db: Session = Depends(get_db)):
    from datetime import date
    try:
        date.fromisoformat(day)
    except ValueError:
        raise HTTPException(422, 'Ngày không hợp lệ')
    settings = get_settings(db)
    if day not in (settings.closed_dates or []):
        raise HTTPException(404, 'Ngày nghỉ không tồn tại')
    now = datetime.now(TZ)
    sync_expired_busy(settings, now)
    settings.closed_dates = [d for d in settings.closed_dates if d != day]
    db.commit()
    db.refresh(settings)
    return evaluate(settings, now)


@router.put('/merchant/store/custom-hours', response_model=StoreOut)
def upsert_custom_hours(payload: CustomHoursWrite, db: Session = Depends(get_db)):
    settings = get_settings(db)
    now = datetime.now(TZ)
    sync_expired_busy(settings, now)
    updated = dict(settings.custom_hours or {})
    updated[payload.date] = {'open': payload.open, 'close': payload.close}
    settings.custom_hours = dict(sorted(updated.items()))
    db.commit()
    db.refresh(settings)
    return evaluate(settings, now)


@router.delete('/merchant/store/custom-hours/{day}', response_model=StoreOut)
def remove_custom_hours(day: str, db: Session = Depends(get_db)):
    from datetime import date
    try:
        date.fromisoformat(day)
    except ValueError:
        raise HTTPException(422, 'Ngày không hợp lệ')
    settings = get_settings(db)
    current = dict(settings.custom_hours or {})
    if day not in current:
        raise HTTPException(404, 'Lịch hoạt động tùy chỉnh không tồn tại')
    now = datetime.now(TZ)
    sync_expired_busy(settings, now)
    current.pop(day, None)
    settings.custom_hours = dict(sorted(current.items()))
    db.commit()
    db.refresh(settings)
    return evaluate(settings, now)
