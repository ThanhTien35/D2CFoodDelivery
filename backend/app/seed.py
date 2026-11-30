from datetime import datetime
from sqlalchemy import select
from sqlalchemy.orm import Session
from .models import Food, FoodSize, FoodTopping, Voucher

def seed_data(db: Session):
    if db.scalar(select(Food.id).limit(1)) is None:
        db.add_all([
            Food(id=1, name='Bún bò Huế', category='Món nước', emoji='🍜', base_price=45000,
                 sizes=[FoodSize(id=1, name='Nhỏ', extra_price=0), FoodSize(id=2, name='Lớn', extra_price=10000)],
                 toppings=[FoodTopping(id=1, name='Thêm thịt', price=15000), FoodTopping(id=2, name='Thêm chả', price=10000)]),
            Food(id=2, name='Cơm gà', category='Cơm', emoji='🍚', base_price=50000,
                 sizes=[FoodSize(id=3, name='Thường', extra_price=0), FoodSize(id=4, name='Đặc biệt', extra_price=15000)],
                 toppings=[FoodTopping(id=3, name='Trứng', price=8000)]),
            Food(id=3, name='Trà đào', category='Đồ uống', emoji='🥤', base_price=25000,
                 sizes=[FoodSize(id=5, name='M', extra_price=0), FoodSize(id=6, name='L', extra_price=7000)],
                 toppings=[FoodTopping(id=4, name='Trân châu', price=5000)]),
        ])
    if db.scalar(select(Voucher.code).limit(1)) is None:
        db.add_all([
            Voucher(code='WELCOME10', kind='PERCENT', value=10, min_subtotal=50000,
                    max_discount=30000, expires_at=datetime(2027, 12, 31, 23, 59, 59), usage_limit=100, used_count=0),
            Voucher(code='SAVE20K', kind='FIXED', value=20000, min_subtotal=100000,
                    max_discount=None, expires_at=datetime(2027, 12, 31, 23, 59, 59), usage_limit=50, used_count=0),
        ])
    db.commit()
