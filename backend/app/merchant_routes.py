from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from .database import get_db
from .models import Food, FoodSize, FoodTopping, Voucher
from .schemas import FoodOut, SizeOut, ToppingOut, VoucherOut
from .merchant_schemas import FoodWrite, AvailabilityWrite, SizeWrite, ToppingWrite, VoucherWrite, VoucherEdit

router = APIRouter(prefix='/merchant', tags=['Merchant Management (DEMO - NO AUTH)'])

def get_food_or_404(db: Session, food_id: int) -> Food:
    food = db.scalar(select(Food).where(Food.id == food_id).options(selectinload(Food.sizes), selectinload(Food.toppings)))
    if food is None:
        raise HTTPException(404, 'Không tìm thấy món')
    return food

def commit(db: Session):
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise

@router.get('/foods', response_model=list[FoodOut])
def merchant_foods(db: Session = Depends(get_db)):
    return db.scalars(select(Food).options(selectinload(Food.sizes), selectinload(Food.toppings)).order_by(Food.id)).all()

@router.post('/foods', response_model=FoodOut, status_code=201)
def create_food(payload: FoodWrite, db: Session = Depends(get_db)):
    food = Food(**payload.model_dump())
    # New food needs a required size before customer can order.
    food.sizes.append(FoodSize(name='Mặc định', extra_price=0))
    db.add(food)
    commit(db)
    return get_food_or_404(db, food.id)

@router.put('/foods/{food_id}', response_model=FoodOut)
def edit_food(food_id: int, payload: FoodWrite, db: Session = Depends(get_db)):
    food = get_food_or_404(db, food_id)
    for key, value in payload.model_dump().items():
        setattr(food, key, value)
    commit(db)
    return get_food_or_404(db, food_id)

@router.patch('/foods/{food_id}/availability', response_model=FoodOut)
def change_availability(food_id: int, payload: AvailabilityWrite, db: Session = Depends(get_db)):
    food = get_food_or_404(db, food_id)
    food.available = payload.available
    commit(db)
    return get_food_or_404(db, food_id)

@router.post('/foods/{food_id}/sizes', response_model=SizeOut, status_code=201)
def add_size(food_id: int, payload: SizeWrite, db: Session = Depends(get_db)):
    get_food_or_404(db, food_id)
    obj = FoodSize(food_id=food_id, **payload.model_dump())
    db.add(obj)
    commit(db)
    db.refresh(obj)
    return obj

@router.put('/sizes/{size_id}', response_model=SizeOut)
def edit_size(size_id: int, payload: SizeWrite, db: Session = Depends(get_db)):
    obj = db.get(FoodSize, size_id)
    if obj is None:
        raise HTTPException(404, 'Không tìm thấy size')
    for key, value in payload.model_dump().items():
        setattr(obj, key, value)
    commit(db)
    db.refresh(obj)
    return obj

@router.delete('/sizes/{size_id}', status_code=204)
def delete_size(size_id: int, db: Session = Depends(get_db)):
    obj = db.get(FoodSize, size_id)
    if obj is None:
        raise HTTPException(404, 'Không tìm thấy size')
    count = db.query(FoodSize).filter(FoodSize.food_id == obj.food_id).count()
    if count <= 1:
        raise HTTPException(409, 'Món phải có ít nhất một size')
    db.delete(obj)
    commit(db)

@router.post('/foods/{food_id}/toppings', response_model=ToppingOut, status_code=201)
def add_topping(food_id: int, payload: ToppingWrite, db: Session = Depends(get_db)):
    get_food_or_404(db, food_id)
    obj = FoodTopping(food_id=food_id, **payload.model_dump())
    db.add(obj)
    commit(db)
    db.refresh(obj)
    return obj

@router.put('/toppings/{topping_id}', response_model=ToppingOut)
def edit_topping(topping_id: int, payload: ToppingWrite, db: Session = Depends(get_db)):
    obj = db.get(FoodTopping, topping_id)
    if obj is None:
        raise HTTPException(404, 'Không tìm thấy topping')
    for key, value in payload.model_dump().items():
        setattr(obj, key, value)
    commit(db)
    db.refresh(obj)
    return obj

@router.delete('/toppings/{topping_id}', status_code=204)
def delete_topping(topping_id: int, db: Session = Depends(get_db)):
    obj = db.get(FoodTopping, topping_id)
    if obj is None:
        raise HTTPException(404, 'Không tìm thấy topping')
    db.delete(obj)
    commit(db)

@router.post('/vouchers', response_model=VoucherOut, status_code=201)
def create_voucher(payload: VoucherWrite, db: Session = Depends(get_db)):
    if db.get(Voucher, payload.code) is not None:
        raise HTTPException(409, 'Mã voucher đã tồn tại')
    voucher = Voucher(**payload.model_dump(), used_count=0)
    db.add(voucher)
    commit(db)
    db.refresh(voucher)
    return voucher

@router.put('/vouchers/{code}', response_model=VoucherOut)
def edit_voucher(code: str, payload: VoucherEdit, db: Session = Depends(get_db)):
    voucher = db.get(Voucher, code.upper())
    if voucher is None:
        raise HTTPException(404, 'Không tìm thấy voucher')
    if payload.usage_limit < voucher.used_count:
        raise HTTPException(422, 'Giới hạn lượt dùng không được nhỏ hơn số lượt đã sử dụng')
    for key, value in payload.model_dump().items():
        setattr(voucher, key, value)
    commit(db)
    db.refresh(voucher)
    return voucher

@router.patch('/vouchers/{code}/disable', response_model=VoucherOut)
def disable_voucher(code: str, db: Session = Depends(get_db)):
    voucher = db.get(Voucher, code.upper())
    if voucher is None:
        raise HTTPException(404, 'Không tìm thấy voucher')
    voucher.usage_limit = max(voucher.used_count, 0)
    commit(db)
    db.refresh(voucher)
    return voucher
