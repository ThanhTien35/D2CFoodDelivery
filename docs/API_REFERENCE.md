# API Reference

Interactive OpenAPI documentation is available locally at `http://127.0.0.1:8000/docs` when the FastAPI server is running.

---

## Health & Readiness
- `GET /health` — Basic service health check.
- `GET /health/ready` — Readiness probe.

## Menu & Vouchers (Customer)
- `GET /foods` — List available menu items with sizes and toppings.
- `GET /foods/{food_id}` — Get detailed food item configuration.
- `GET /vouchers` — List active vouchers.

## Merchant Menu & Voucher Management
- `GET /merchant/foods`, `POST /merchant/foods`, `PUT /merchant/foods/{food_id}`, `PATCH /merchant/foods/{food_id}/availability`
- `POST /merchant/foods/{food_id}/sizes`, `PUT /merchant/sizes/{size_id}`, `DELETE /merchant/sizes/{size_id}`
- `POST /merchant/foods/{food_id}/toppings`, `PUT /merchant/toppings/{topping_id}`, `DELETE /merchant/toppings/{topping_id}`
- `POST /merchant/vouchers`, `PUT /merchant/vouchers/{code}`, `PATCH /merchant/vouchers/{code}/disable`

## Shipping Quote, Checkout & Orders
- `GET /shipping/quote` / `POST /shipping/quote` — Compute shipping fee quote (AhaMove Staging or mock mode) with quote ID and expiration.
- `POST /orders` — Place order (`quote_id`, items, `voucher_code`, `payment_method`, customer delivery fields). Validates quote freshness, price binding, store hours, and voucher atomically.
- `GET /orders` — List orders.
- `GET /orders/{order_id}` — Get order details, payment/refund status, and delivery summary.

## Merchant Order Operations & Refund Reconciliation
- `PATCH /merchant/orders/{order_id}/status` — Transition order (`CONFIRMED`, `PREPARING`, `READY`, or `REJECTED` with `rejection_reason`, triggering automatic simulated refund + voucher restoration on paid orders).
- `POST /merchant/orders/{order_id}/refund/reconcile` — Safe manual retry/reconciliation for pending or failed simulated refunds.

## Store Schedules & Availability
- `GET /store/status` — Current effective store status (`OPEN`/`BUSY`/`CLOSED`) and schedule evaluation.
- `GET /merchant/store/settings`, `PUT /merchant/store/settings` — Manage store status (`OPEN`/`BUSY`/`CLOSED`), busy duration, and `weekly_hours`.
- `POST /merchant/store/closures`, `DELETE /merchant/store/closures/{day}` — Manage date-specific closures.
- `PUT /merchant/store/custom-hours`, `DELETE /merchant/store/custom-hours/{day}` — Manage date-specific custom opening/closing hours.

## Delivery, Tracking, Webhook, Rating & Reorder
- `POST /merchant/orders/{order_id}/call-shipper` — Create AhaMove Staging or mock shipment.
- `POST /merchant/orders/{order_id}/reconcile-shipment` — Reconcile ambiguous shipment creation.
- `POST /merchant/orders/{order_id}/sync-shipment` — Trigger authoritative delivery status sync.
- `GET /orders/{order_id}/shipment`, `GET /merchant/shipments` — Query shipment records.
- `PATCH /mock-driver/orders/{order_id}/advance` — Advance simulated driver status (mock mode).
- `POST /webhooks/ahamove/staging` — Receive AhaMove Staging webhook and queue authoritative `sync_pending` handoff.
- `GET /orders/{order_id}/tracking` — Get shipment tracking timeline (`TrackingEvent`s).
- `POST /orders/{order_id}/rating`, `GET /orders/{order_id}/rating` — Submit and read order rating/review.
- `GET /orders/{order_id}/reorder` — Build cart reorder payload from historical order snapshot.

## Notification Device Registration
- `POST /notifications/devices/register` — Register FCM token bound to installation/principal/role.
- `POST /notifications/devices/unregister` — Unregister/deactivate device binding on logout.
