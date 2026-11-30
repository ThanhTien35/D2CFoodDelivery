from datetime import datetime, timezone
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .database import Base

def utc_now():
    return datetime.now(timezone.utc).replace(tzinfo=None)

class Food(Base):
    __tablename__ = 'foods'
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(80))
    emoji: Mapped[str] = mapped_column(String(12), default='🍽️')
    base_price: Mapped[int] = mapped_column(Integer)
    available: Mapped[bool] = mapped_column(Boolean, default=True)
    sizes: Mapped[list['FoodSize']] = relationship(back_populates='food', cascade='all, delete-orphan')
    toppings: Mapped[list['FoodTopping']] = relationship(back_populates='food', cascade='all, delete-orphan')

class FoodSize(Base):
    __tablename__ = 'food_sizes'
    id: Mapped[int] = mapped_column(primary_key=True)
    food_id: Mapped[int] = mapped_column(ForeignKey('foods.id'))
    name: Mapped[str] = mapped_column(String(60))
    extra_price: Mapped[int] = mapped_column(Integer, default=0)
    food: Mapped[Food] = relationship(back_populates='sizes')

class FoodTopping(Base):
    __tablename__ = 'food_toppings'
    id: Mapped[int] = mapped_column(primary_key=True)
    food_id: Mapped[int] = mapped_column(ForeignKey('foods.id'))
    name: Mapped[str] = mapped_column(String(60))
    price: Mapped[int] = mapped_column(Integer, default=0)
    food: Mapped[Food] = relationship(back_populates='toppings')

class Voucher(Base):
    __tablename__ = 'vouchers'
    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    kind: Mapped[str] = mapped_column(String(12))
    value: Mapped[int] = mapped_column(Integer)
    min_subtotal: Mapped[int] = mapped_column(Integer, default=0)
    max_discount: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    usage_limit: Mapped[int] = mapped_column(Integer)
    used_count: Mapped[int] = mapped_column(Integer, default=0)

class Order(Base):
    __tablename__ = 'orders'
    __table_args__ = (
        Index(
            'uq_orders_quote_id_not_null',
            'quote_id',
            unique=True,
            sqlite_where=text('quote_id IS NOT NULL'),
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    customer_id: Mapped[str] = mapped_column(String(60), index=True)
    customer_name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20))
    address: Mapped[str] = mapped_column(Text)
    zone_id: Mapped[str] = mapped_column(String(20))
    payment_method: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), default='PENDING')
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    subtotal: Mapped[int] = mapped_column(Integer)
    discount: Mapped[int] = mapped_column(Integer)
    shipping_fee: Mapped[int] = mapped_column(Integer)
    total: Mapped[int] = mapped_column(Integer)
    voucher_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    voucher_consumed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    voucher_restored_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utc_now, onupdate=utc_now)
    shipping_provider: Mapped[str | None] = mapped_column(String(60), nullable=True, default=None)
    shipping_environment: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    quote_id: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    shipping_service_id: Mapped[str | None] = mapped_column(String(64), nullable=True, default=None)
    delivery_lat: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    delivery_lng: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    delivery_distance_km: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    pickup_name_snapshot: Mapped[str | None] = mapped_column(String(120), nullable=True, default=None)
    pickup_phone_snapshot: Mapped[str | None] = mapped_column(String(20), nullable=True, default=None)
    pickup_address_snapshot: Mapped[str | None] = mapped_column(Text, nullable=True, default=None)
    pickup_lat_snapshot: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    pickup_lng_snapshot: Mapped[float | None] = mapped_column(Float, nullable=True, default=None)
    cod_amount_snapshot: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    provider_payment_method_snapshot: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    item_value_snapshot: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)
    items: Mapped[list['OrderItem']] = relationship(back_populates='order', cascade='all, delete-orphan')

class OrderItem(Base):
    __tablename__ = 'order_items'
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey('orders.id'))
    food_id: Mapped[int] = mapped_column(Integer)
    food_name: Mapped[str] = mapped_column(String(120))
    size_id: Mapped[int] = mapped_column(Integer)
    size_name: Mapped[str] = mapped_column(String(60))
    toppings: Mapped[list] = mapped_column(JSON)
    note: Mapped[str] = mapped_column(Text, default='')
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[int] = mapped_column(Integer)
    line_total: Mapped[int] = mapped_column(Integer)
    order: Mapped[Order] = relationship(back_populates='items')
