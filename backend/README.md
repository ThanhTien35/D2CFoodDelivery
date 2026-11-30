# D2C Food Delivery — Stage 3.1 Backend

Python FastAPI + SQLAlchemy + SQLite. Demo-only API without authentication.

## Windows PowerShell setup

Run these commands **inside the `backend` directory**:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/docs or http://127.0.0.1:8000/health.

## Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Example create order (Swagger POST /orders)

```json
{
  "customer_id": "customer-demo",
  "customer_name": "Khach Demo",
  "phone": "0912345678",
  "address": "123 Duong Mau",
  "zone_id": "middle",
  "payment_method": "COD",
  "voucher_code": "WELCOME10",
  "items": [
    {"food_id": 1, "size_id": 2, "topping_ids": [1], "note": "It cay", "quantity": 2},
    {"food_id": 1, "size_id": 2, "topping_ids": [1], "note": "Khong hanh", "quantity": 1}
  ]
}
```

Expected subtotal 210000, discount 21000, shipping 25000, total 214000.

## Merchant status

`PATCH /merchant/orders/{order_id}/status` with body `{"action":"accept"}` then `{"action":"prepare"}` then `{"action":"ready"}`. For rejection of a PENDING order use `{"action":"reject", "reason":"Het nguyen lieu"}`.

## Database

The SQLite database `d2c_food.db` is created automatically on server startup. It is ignored by Git. Seed data: 3 foods, 2 vouchers, 3 mock shipping zones. Deleting the file resets demo data (only do this when you intentionally want to erase orders).

## Limitations

- No JWT, authorization, user account binding, or role enforcement. `customer_id` is client supplied; all orders are readable to anyone reaching the server. **Use local development only.**
- No real shipping, payment, refund, push notifications, or stock reservation.
- Voucher `used_count` is demo logic; not concurrency-safe across multiple workers. Production needs atomic voucher reservation/update and idempotent order creation.
- Database initialization uses `create_all` for initial schema, not schema migrations.
- Android integration is planned for Stage 3.2; Android local IDs and backend IDs must be mapped using API data rather than assumed to match.
