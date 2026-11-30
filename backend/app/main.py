import os
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Query
from sqlalchemy import select, text
from sqlalchemy.orm import Session, selectinload

from . import database as database_module
from .ahamove_client import (
    AhaMoveApiError,
    AhaMoveAuthError,
    AhaMoveInvalidResponseError,
    AhaMoveNetworkError,
    AhaMoveTimeoutError,
)
from .ahamove_shipping import AhaMoveShippingValidationError
from .ahamove_webhook_routes import router as ahamove_webhook_router
from .config import (
    AhaMoveConfigError,
    NotificationConfigError,
    NotificationProviderMode,
    ProviderMode,
    Settings,
    load_notification_settings,
    load_settings,
)
from .database import Base, get_db
from .models import Food, Order, Voucher
from .schemas import (
    FoodOut,
    OrderCreate,
    OrderOut,
    ShippingOut,
    ShippingQuoteIn,
    ShippingQuoteOut,
    StatusUpdate,
    VoucherOut,
)
from .merchant_routes import router as merchant_router
from .store_routes import router as store_router, get_settings, evaluate, sync_expired_busy, ensure_busy_until_column, ensure_custom_hours_column, TZ
from . import store_models, delivery_models, delivery_tracking_models, notification_models, payment_models  # Register tables before create_all
from .delivery_routes import router as delivery_router
from .delivery_sync_scheduler import DeliverySyncScheduler
from .delivery_tracking_routes import router as tracking_router
from .notification_routes import router as notification_router
from .notification_scheduler import NotificationScheduler
from .payment_adapter import MockPaymentAdapter, PaymentAdapter
from .payment_service import RefundService, reject_order_with_compensation
from .seed import seed_data
from .services import attach_order_delivery_summaries, change_status, compute_cart_fingerprint, create_order, shipping_fee
from .shipping_quote_service import QuoteError, QuoteRecord, QuoteStore, ShippingQuoteService

_ORDER_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("shipping_provider", "VARCHAR(60) DEFAULT NULL"),
    ("shipping_environment", "VARCHAR(32) DEFAULT NULL"),
    ("quote_id", "VARCHAR(64) DEFAULT NULL"),
    ("shipping_service_id", "VARCHAR(64) DEFAULT NULL"),
    ("delivery_lat", "FLOAT DEFAULT NULL"),
    ("delivery_lng", "FLOAT DEFAULT NULL"),
    ("delivery_distance_km", "FLOAT DEFAULT NULL"),
    ("pickup_name_snapshot", "VARCHAR(120) DEFAULT NULL"),
    ("pickup_phone_snapshot", "VARCHAR(20) DEFAULT NULL"),
    ("pickup_address_snapshot", "TEXT DEFAULT NULL"),
    ("pickup_lat_snapshot", "FLOAT DEFAULT NULL"),
    ("pickup_lng_snapshot", "FLOAT DEFAULT NULL"),
    ("cod_amount_snapshot", "INTEGER DEFAULT NULL"),
    ("provider_payment_method_snapshot", "VARCHAR(32) DEFAULT NULL"),
    ("item_value_snapshot", "INTEGER DEFAULT NULL"),
)

_DEFAULT_ENV_FILE = Path(__file__).resolve().parent.parent / ".env"
_quote_store = QuoteStore()


def ensure_order_shipping_columns(target_engine=None) -> None:
    """Idempotent migration: add shipping columns & partial unique quote_id index."""
    eng = target_engine or database_module.engine
    with eng.connect() as conn:
        cursor = conn.exec_driver_sql("PRAGMA table_info(orders)").fetchall()
        existing_cols = {row[1] for row in cursor}
        for col_name, col_def in _ORDER_MIGRATION_COLUMNS:
            if col_name not in existing_cols:
                conn.exec_driver_sql(
                    f"ALTER TABLE orders ADD COLUMN {col_name} {col_def}"
                )
        conn.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_orders_quote_id_not_null "
            "ON orders (quote_id) WHERE quote_id IS NOT NULL"
        )
        conn.commit()


_SHIPMENT_EXTRA_COLUMNS: tuple[tuple[str, str], ...] = (
    ("provider_order_id", "VARCHAR(64) DEFAULT NULL"),
    ("provider_tracking_url", "TEXT DEFAULT NULL"),
    ("provider_status", "VARCHAR(32) DEFAULT NULL"),
    ("provider_sub_status", "VARCHAR(32) DEFAULT NULL"),
    ("provider_environment", "VARCHAR(32) DEFAULT NULL"),
    ("provider_fee_snapshot", "INTEGER DEFAULT NULL"),
    ("latest_provider_fee_snapshot", "INTEGER DEFAULT NULL"),
    ("provider_supplier_id", "VARCHAR(64) DEFAULT NULL"),
    ("creation_attempt_ref", "VARCHAR(64) DEFAULT NULL"),
    ("fee_reconciliation_status", "VARCHAR(32) DEFAULT NULL"),
    ("provider_event_time", "INTEGER DEFAULT NULL"),
    ("last_provider_update_at", "DATETIME DEFAULT NULL"),
    ("last_synced_at", "DATETIME DEFAULT NULL"),
    ("sync_version", "INTEGER NOT NULL DEFAULT 0"),
    ("sync_pending", "BOOLEAN NOT NULL DEFAULT 0"),
    ("sync_requested_generation", "INTEGER NOT NULL DEFAULT 0"),
    ("sync_processed_generation", "INTEGER NOT NULL DEFAULT 0"),
    ("sync_requested_at", "DATETIME DEFAULT NULL"),
    ("next_sync_at", "DATETIME DEFAULT NULL"),
    ("sync_failure_count", "INTEGER NOT NULL DEFAULT 0"),
    ("last_sync_error_code", "VARCHAR(64) DEFAULT NULL"),
)


def ensure_delivery_tables_and_columns(target_engine=None) -> None:
    """Idempotent SQLite migration for shipments (nullable driver fields + provider columns) and delivery_creation_attempts."""
    eng = target_engine or database_module.engine
    delivery_models.DeliveryCreationAttempt.__table__.create(bind=eng, checkfirst=True)
    with eng.connect() as conn:
        cols_info = conn.exec_driver_sql("PRAGMA table_info(shipments)").fetchall()
        if not cols_info:
            delivery_models.Shipment.__table__.create(bind=eng, checkfirst=True)
            return

        col_map = {row[1]: row for row in cols_info}
        needs_rebuild = any(
            col in col_map and col_map[col][3] == 1
            for col in ("driver_name", "driver_phone", "driver_plate")
        )
        if needs_rebuild:
            conn.exec_driver_sql("PRAGMA foreign_keys=OFF")
            try:
                conn.exec_driver_sql(
                    """
                    CREATE TABLE shipments_new (
                        id INTEGER PRIMARY KEY,
                        order_id INTEGER NOT NULL UNIQUE REFERENCES orders(id),
                        provider VARCHAR(60) NOT NULL DEFAULT 'Mock Delivery',
                        tracking_code VARCHAR(60) NOT NULL UNIQUE,
                        status VARCHAR(32) NOT NULL DEFAULT 'DRIVER_ASSIGNED',
                        pickup_name VARCHAR(120) NOT NULL,
                        pickup_phone VARCHAR(20) NOT NULL,
                        pickup_address TEXT NOT NULL,
                        recipient_name VARCHAR(120) NOT NULL,
                        recipient_phone VARCHAR(20) NOT NULL,
                        recipient_address TEXT NOT NULL,
                        delivery_note TEXT NOT NULL DEFAULT '',
                        cod_amount INTEGER NOT NULL,
                        driver_name VARCHAR(120) DEFAULT NULL,
                        driver_phone VARCHAR(20) DEFAULT NULL,
                        driver_plate VARCHAR(30) DEFAULT NULL,
                        provider_order_id VARCHAR(64) DEFAULT NULL,
                        provider_tracking_url TEXT DEFAULT NULL,
                        provider_status VARCHAR(32) DEFAULT NULL,
                        provider_sub_status VARCHAR(32) DEFAULT NULL,
                        provider_environment VARCHAR(32) DEFAULT NULL,
                        provider_fee_snapshot INTEGER DEFAULT NULL,
                        latest_provider_fee_snapshot INTEGER DEFAULT NULL,
                        provider_supplier_id VARCHAR(64) DEFAULT NULL,
                        creation_attempt_ref VARCHAR(64) DEFAULT NULL,
                        fee_reconciliation_status VARCHAR(32) DEFAULT NULL,
                        provider_event_time INTEGER DEFAULT NULL,
                        last_provider_update_at DATETIME DEFAULT NULL,
                        last_synced_at DATETIME DEFAULT NULL,
                        sync_version INTEGER NOT NULL DEFAULT 0,
                        sync_pending BOOLEAN NOT NULL DEFAULT 0,
                        sync_requested_generation INTEGER NOT NULL DEFAULT 0,
                        sync_processed_generation INTEGER NOT NULL DEFAULT 0,
                        sync_requested_at DATETIME DEFAULT NULL,
                        next_sync_at DATETIME DEFAULT NULL,
                        sync_failure_count INTEGER NOT NULL DEFAULT 0,
                        last_sync_error_code VARCHAR(64) DEFAULT NULL,
                        created_at DATETIME NOT NULL,
                        updated_at DATETIME NOT NULL
                    )
                    """
                )
                common_cols = [
                    "id", "order_id", "provider", "tracking_code", "status",
                    "pickup_name", "pickup_phone", "pickup_address",
                    "recipient_name", "recipient_phone", "recipient_address",
                    "delivery_note", "cod_amount", "driver_name", "driver_phone", "driver_plate",
                    "created_at", "updated_at",
                ]
                for extra_name, _ in _SHIPMENT_EXTRA_COLUMNS:
                    if extra_name in col_map:
                        common_cols.append(extra_name)
                cols_csv = ", ".join(common_cols)
                conn.exec_driver_sql(
                    f"INSERT INTO shipments_new ({cols_csv}) SELECT {cols_csv} FROM shipments"
                )
                conn.exec_driver_sql("DROP TABLE shipments")
                conn.exec_driver_sql("ALTER TABLE shipments_new RENAME TO shipments")
                fk_violations = conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
                if fk_violations:
                    raise RuntimeError(f"Foreign key violation after shipments migration: {fk_violations}")
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        else:
            for col_name, col_def in _SHIPMENT_EXTRA_COLUMNS:
                if col_name not in col_map:
                    conn.exec_driver_sql(f"ALTER TABLE shipments ADD COLUMN {col_name} {col_def}")
            conn.commit()

        conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_shipments_order_id ON shipments (order_id)")
        conn.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_shipments_env_provider_order_id "
            "ON shipments (provider_environment, provider_order_id) WHERE provider_order_id IS NOT NULL"
        )
        conn.exec_driver_sql(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_shipments_creation_attempt_ref "
            "ON shipments (creation_attempt_ref) WHERE creation_attempt_ref IS NOT NULL"
        )
        conn.commit()


def get_provider_settings() -> Settings:
    try:
        return load_settings(env_file=_DEFAULT_ENV_FILE)
    except AhaMoveConfigError as exc:
        raise HTTPException(
            status_code=503,
            detail={"code": "PROVIDER_CONFIGURATION_ERROR", "message": str(exc)},
        ) from None


def get_quote_store() -> QuoteStore:
    return _quote_store


def get_shipping_quote_service(
    provider_settings: Settings = Depends(get_provider_settings),
    quote_store: QuoteStore = Depends(get_quote_store),
) -> ShippingQuoteService:
    return ShippingQuoteService(provider_settings, quote_store)


def ensure_notification_tables_and_columns(target_engine=None) -> None:
    """Idempotent additive migration for notification_devices, installation bindings, outbox, and deliveries."""
    eng = target_engine or database_module.engine
    notification_models.NotificationDevice.__table__.create(bind=eng, checkfirst=True)
    notification_models.NotificationInstallationBinding.__table__.create(bind=eng, checkfirst=True)
    notification_models.NotificationOutbox.__table__.create(bind=eng, checkfirst=True)
    notification_models.NotificationDelivery.__table__.create(bind=eng, checkfirst=True)
    with eng.connect() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(notification_deliveries)").fetchall()}
        if "target_binding_version" not in cols:
            conn.exec_driver_sql("ALTER TABLE notification_deliveries ADD COLUMN target_binding_version INTEGER DEFAULT NULL")
            conn.commit()


def ensure_payment_tables_and_columns(target_engine=None) -> None:
    """Idempotent additive migration for voucher consumption markers and payment/refund/ledger tables."""
    eng = target_engine or database_module.engine
    payment_models.PaymentTransaction.__table__.create(bind=eng, checkfirst=True)
    payment_models.RefundTransaction.__table__.create(bind=eng, checkfirst=True)
    payment_models.SimulatedPaymentLedger.__table__.create(bind=eng, checkfirst=True)
    with eng.connect() as conn:
        cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(orders)").fetchall()}
        if "voucher_consumed_at" not in cols:
            conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN voucher_consumed_at DATETIME DEFAULT NULL")
        if "voucher_restored_at" not in cols:
            conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN voucher_restored_at DATETIME DEFAULT NULL")
        conn.commit()


@asynccontextmanager
async def lifespan(app: FastAPI):
    scheduler: DeliverySyncScheduler | None = None
    notif_scheduler: NotificationScheduler | None = None
    if get_db not in app.dependency_overrides:
        eng = database_module.engine
        Base.metadata.create_all(bind=eng)
        ensure_busy_until_column(eng)
        ensure_custom_hours_column(eng)
        ensure_order_shipping_columns(eng)
        ensure_delivery_tables_and_columns(eng)
        ensure_notification_tables_and_columns(eng)
        ensure_payment_tables_and_columns(eng)
        with database_module.SessionLocal() as db:
            seed_data(db)
        if os.environ.get("D2C_TEST_MODE") != "1":
            try:
                cfg = load_settings(env_file=_DEFAULT_ENV_FILE)
                if cfg.polling_enabled and cfg.provider_mode == ProviderMode.AHAMOVE_STAGING:
                    scheduler = DeliverySyncScheduler(
                        session_factory=database_module.SessionLocal,
                        settings_provider=lambda: load_settings(env_file=_DEFAULT_ENV_FILE),
                    )
                    await scheduler.start()
            except AhaMoveConfigError:
                scheduler = None
            try:
                notif_cfg = load_notification_settings(env_file=_DEFAULT_ENV_FILE)
                if notif_cfg.polling_enabled and notif_cfg.mode != NotificationProviderMode.DISABLED:
                    if notif_cfg.mode == NotificationProviderMode.FIREBASE:
                        notif_cfg.validate_firebase_configuration()
                    notif_scheduler = NotificationScheduler(
                        session_factory=database_module.SessionLocal,
                        settings_provider=lambda: load_notification_settings(env_file=_DEFAULT_ENV_FILE),
                    )
                    await notif_scheduler.start()
            except NotificationConfigError:
                notif_scheduler = None
    try:
        yield
    finally:
        if notif_scheduler is not None:
            await notif_scheduler.stop()
        if scheduler is not None:
            await scheduler.stop()


app = FastAPI(title='D2C Food Delivery API', version='5.1.0', lifespan=lifespan)

app.include_router(merchant_router)
app.include_router(store_router)
app.include_router(delivery_router)
app.include_router(tracking_router)
app.include_router(ahamove_webhook_router)
app.include_router(notification_router)


@app.get('/health')
def health():
    return {'status': 'ok', 'stage': '5.1'}


@app.get('/health/ready')
def health_ready(db: Session = Depends(get_db)):
    try:
        db.execute(text('SELECT 1'))
    except Exception:
        raise HTTPException(status_code=503, detail='Database unavailable')
    return {'status': 'ready', 'database': 'ok', 'stage': '5.1'}


@app.get('/foods', response_model=list[FoodOut])
def list_foods(db: Session = Depends(get_db)):
    return db.scalars(select(Food).options(selectinload(Food.sizes), selectinload(Food.toppings)).order_by(Food.id)).all()


@app.get('/foods/{food_id}', response_model=FoodOut)
def get_food(food_id: int, db: Session = Depends(get_db)):
    food = db.scalar(select(Food).where(Food.id == food_id).options(selectinload(Food.sizes), selectinload(Food.toppings)))
    if food is None:
        raise HTTPException(404, 'Không tìm thấy món')
    return food


@app.get('/vouchers', response_model=list[VoucherOut])
def list_vouchers(db: Session = Depends(get_db)):
    return db.scalars(select(Voucher).order_by(Voucher.code)).all()


@app.get('/shipping/quote', response_model=ShippingOut)
def quote_shipping(
    zone_id: str,
    provider_settings: Settings = Depends(get_provider_settings),
):
    if provider_settings.provider_mode in (
        ProviderMode.AHAMOVE_STAGING,
        ProviderMode.AHAMOVE_PRODUCTION,
    ):
        raise HTTPException(
            status_code=409,
            detail={
                'code': 'LEGACY_ZONE_QUOTE_DISABLED',
                'message': 'Chế độ AhaMove không hỗ trợ báo giá theo zone_id',
            },
        )
    return ShippingOut(zone_id=zone_id, fee=shipping_fee(zone_id))


@app.post('/shipping/quote', response_model=ShippingQuoteOut)
def create_shipping_quote(
    payload: ShippingQuoteIn,
    db: Session = Depends(get_db),
    quote_service: ShippingQuoteService = Depends(get_shipping_quote_service),
):
    try:
        record = quote_service.create_quote(
            db=db,
            customer_id=payload.customer_id,
            customer_name=payload.customer_name,
            phone=payload.phone,
            address=payload.address,
            lat=payload.lat,
            lng=payload.lng,
            payment_method=payload.payment_method,
            items=payload.items,
            voucher_code=payload.voucher_code,
            zone_id=payload.zone_id,
        )
    except AhaMoveConfigError as exc:
        raise HTTPException(503, detail={'code': 'PROVIDER_CONFIGURATION_ERROR', 'message': str(exc)}) from None
    except AhaMoveShippingValidationError as exc:
        raise HTTPException(422, detail={'code': 'INVALID_SHIPPING_INPUT', 'message': str(exc)}) from None
    except AhaMoveTimeoutError:
        raise HTTPException(504, detail={'code': 'PROVIDER_TIMEOUT', 'message': 'Hết thời gian chờ báo giá từ đối tác vận chuyển'}) from None
    except AhaMoveNetworkError:
        raise HTTPException(503, detail={'code': 'PROVIDER_UNAVAILABLE', 'message': 'Không thể kết nối đối tác vận chuyển'}) from None
    except AhaMoveAuthError:
        raise HTTPException(502, detail={'code': 'PROVIDER_AUTH_ERROR', 'message': 'Lỗi xác thực với đối tác vận chuyển'}) from None
    except AhaMoveInvalidResponseError as exc:
        raise HTTPException(502, detail={'code': 'INVALID_PROVIDER_RESPONSE', 'message': str(exc)}) from None
    except AhaMoveApiError:
        raise HTTPException(502, detail={'code': 'PROVIDER_API_ERROR', 'message': 'Đối tác vận chuyển từ chối yêu cầu báo giá'}) from None
    except QuoteError as exc:
        raise HTTPException(exc.status_code, detail={'code': exc.code, 'message': str(exc)}) from None

    return ShippingQuoteOut(
        quote_id=record.quote_id,
        provider=record.provider,
        environment=record.environment,
        is_mock=record.is_mock,
        service_id=record.service_id,
        subtotal=record.subtotal,
        discount=record.discount,
        net_goods_value=record.net_goods_value,
        shipping_fee=record.shipping_fee,
        total=record.customer_total,
        cod_amount=record.cod_amount,
        provider_payment_method=record.provider_payment_method,
        distance_km=record.distance_km,
        duration_seconds=record.duration_seconds,
        total_fee=record.total_fee,
        total_price=record.total_price,
        fee_source_field=record.fee_source_field,
        quoted_at=record.quoted_at,
        expires_at=record.expires_at,
        address_verification_status=record.address_verification_status,
    )


@app.post('/orders', response_model=OrderOut, status_code=201)
def place_order(
    payload: OrderCreate,
    db: Session = Depends(get_db),
    provider_settings: Settings = Depends(get_provider_settings),
    quote_store: QuoteStore = Depends(get_quote_store),
):
    settings = get_settings(db)
    now = datetime.now(TZ)
    sync_expired_busy(settings, now)
    state = evaluate(settings, now)
    if not state.is_accepting_orders:
        raise HTTPException(status_code=409, detail=state.reason)

    is_ahamove = provider_settings.provider_mode in (
        ProviderMode.AHAMOVE_STAGING,
        ProviderMode.AHAMOVE_PRODUCTION,
    )
    reserved_quote: QuoteRecord | None = None
    cart_fp = compute_cart_fingerprint(payload.items, payload.voucher_code)

    if is_ahamove or payload.quote_id is not None:
        if not payload.quote_id:
            raise HTTPException(
                422,
                detail={'code': 'QUOTE_REQUIRED', 'message': 'Bắt buộc phải có quote_id trong chế độ AhaMove'},
            )
        try:
            reserved_quote = quote_store.reserve(
                quote_id=payload.quote_id,
                provider_mode=provider_settings.provider_mode,
                customer_id=payload.customer_id,
                recipient_name=payload.customer_name,
                recipient_phone=payload.phone,
                address=payload.address,
                lat=payload.lat,
                lng=payload.lng,
                payment_method=payload.payment_method,
                cart_fingerprint=cart_fp,
            )
        except QuoteError as exc:
            raise HTTPException(exc.status_code, detail={'code': exc.code, 'message': str(exc)}) from None

    committed = False

    def _mark_consumed() -> None:
        nonlocal committed
        committed = True
        if reserved_quote is not None:
            quote_store.confirm_consumed(reserved_quote.quote_id)

    try:
        order = create_order(
            db,
            payload,
            provider_mode=provider_settings.provider_mode,
            quote=reserved_quote,
            on_committed=_mark_consumed,
        )
    except Exception:
        if reserved_quote is not None and not committed:
            quote_store.release_reservation(reserved_quote.quote_id)
        raise

    return attach_order_delivery_summaries(db, [order])[0]


@app.get('/orders', response_model=list[OrderOut])
def list_orders(customer_id: str | None = Query(default=None), db: Session = Depends(get_db)):
    stmt = select(Order).options(selectinload(Order.items)).order_by(Order.created_at.desc(), Order.id.desc())
    if customer_id is not None:
        stmt = stmt.where(Order.customer_id == customer_id)
    orders = list(db.scalars(stmt).all())
    return attach_order_delivery_summaries(db, orders)


@app.get('/orders/{order_id}', response_model=OrderOut)
def get_order(order_id: int, db: Session = Depends(get_db)):
    order = db.scalar(select(Order).where(Order.id == order_id).options(selectinload(Order.items)))
    if order is None:
        raise HTTPException(404, 'Không tìm thấy đơn')
    return attach_order_delivery_summaries(db, [order])[0]


def get_payment_adapter(db: Session = Depends(get_db)) -> PaymentAdapter:
    from sqlalchemy.orm import sessionmaker
    sf = sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)
    return MockPaymentAdapter(sf)


@app.patch('/merchant/orders/{order_id}/status', response_model=OrderOut)
def merchant_update(
    order_id: int,
    payload: StatusUpdate,
    db: Session = Depends(get_db),
    payment_adapter: PaymentAdapter = Depends(get_payment_adapter),
):
    order = db.scalar(select(Order).where(Order.id == order_id).options(selectinload(Order.items)))
    if order is None:
        raise HTTPException(404, 'Không tìm thấy đơn')
    if payload.action == 'reject':
        updated = reject_order_with_compensation(db, order, payload.reason, adapter=payment_adapter)
        return attach_order_delivery_summaries(db, [updated])[0]
    if payload.action == 'refund':
        if order.payment_method != 'MOCK_PREPAID':
            raise HTTPException(409, 'Chỉ đơn thanh toán trước mới có thể hoàn tiền')
        from sqlalchemy.orm import sessionmaker
        sf = sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)
        RefundService(sf, payment_adapter).execute_refund(order.id, force_retry=True)
        db.expire_all()
        refreshed = db.scalar(select(Order).where(Order.id == order_id).options(selectinload(Order.items)))
        return attach_order_delivery_summaries(db, [refreshed])[0]
    updated = change_status(db, order, payload)
    return attach_order_delivery_summaries(db, [updated])[0]


@app.post('/merchant/orders/{order_id}/refund/reconcile', response_model=OrderOut)
def reconcile_order_refund(
    order_id: int,
    db: Session = Depends(get_db),
    payment_adapter: PaymentAdapter = Depends(get_payment_adapter),
):
    order = db.scalar(select(Order).where(Order.id == order_id).options(selectinload(Order.items)))
    if order is None:
        raise HTTPException(404, 'Không tìm thấy đơn')
    from sqlalchemy.orm import sessionmaker
    sf = sessionmaker(bind=db.get_bind(), autoflush=False, expire_on_commit=False)
    RefundService(sf, payment_adapter).reconcile_refund(order.id)
    db.expire_all()
    refreshed = db.scalar(select(Order).where(Order.id == order_id).options(selectinload(Order.items)))
    return attach_order_delivery_summaries(db, [refreshed])[0]
