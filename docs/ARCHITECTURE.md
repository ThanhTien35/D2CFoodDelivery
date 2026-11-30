# Architecture Overview

## 1. High-Level System Architecture

D2C Food Delivery is a two-tier system: a **native Android client** (Kotlin + Jetpack Compose) communicating over REST (`http://10.0.2.2:8000/`) with a **FastAPI modular monolithic backend** backed by SQLite.

```mermaid
flowchart LR
    A["Android App (Customer & Merchant)\nKotlin + Compose + MVVM"] -->|REST / JSON| B["FastAPI Modular Monolith\n(backend/app/)"]
    B -->|SQLAlchemy ORM| C["SQLite Database"]
    B -->|HTTPS (Staging)| D["AhaMove Staging API"]
    B -->|Firebase Admin SDK| E["Firebase Cloud Messaging"]
    E -->|Push Data Payload| A
```

---

## 2. Android Architecture (`app/src/main/java/com/example/d2cfooddelivery/`)
- **UI Layer (`ui/`):** Jetpack Compose screens separated into `auth/`, `customer/` (menu, detail, cart, checkout, tracking, order history/detail), and `merchant/` (orders, call shipper, mock driver, store operations/custom schedules).
- **ViewModel & State (`viewmodel/`):** `RemoteViewModel`, `OrderSyncViewModel`, and `StateFlow` UI state holders (`CheckoutQuoteState`, `DeliveryUiState`, `DeliveryLocationState`).
- **Data & Network (`data/`, `network/`):** Retrofit API interfaces (`FoodDeliveryApi`, `StoreApi`, `DeliveryApi`, `TrackingApi`, `NotificationApi`), `RemoteMapper`, `ShippingRepository`, `DeliveryRepository`, `NotificationRepository`, `AddressGeocodingRepository`.
- **Notification Runtime (`notification/`):** `D2CFirebaseMessagingService`, `NotificationRegistrationCoordinator`, `NotificationDedupStore`, `NotificationSessionStore`, `NotificationPublisher`.

---

## 3. Backend Modular Monolith (`backend/app/`)
- **API Routers:** `main.py` (catalog, quotes, orders, checkout, refund reconcile), `merchant_routes.py`, `store_routes.py`, `delivery_routes.py`, `delivery_tracking_routes.py`, `notification_routes.py`, `ahamove_webhook_routes.py`.
- **Checkout & Quote Lifecycle:** `shipping_quote_service.py` issues server-signed/expiring quotes stored in an in-memory `QuoteStore`. `services.py` validates quote freshness, item prices, and voucher rules atomically at checkout (`POST /orders`) with duplicate-checkout prevention.
- **Simulated Payment & Refund Compensation:** `payment_service.py` + `payment_adapter.py` record simulated prepaid capture and execute automatic full refund compensation + idempotent voucher restoration when a merchant rejects a paid order, with safe manual retry (`POST /merchant/orders/{order_id}/refund/reconcile`).
- **Delivery Creation, Sync & Webhook Handoff:** `delivery_creation_service.py` creates AhaMove Staging shipments (or mock shipments) with reconciliation recovery (`reconcile-shipment`). `DeliverySyncScheduler` polls non-terminal `AhaMove` shipments (or `sync_pending=True` rows queued by `/webhooks/ahamove/staging`), verifying authoritative provider state before persisting `TrackingEvent`s.
- **Notification Outbox & Scheduler:** Order/delivery/refund state transitions write transactional rows to `NotificationOutbox`. `NotificationScheduler` leases pending rows, dispatches via `FirebaseNotificationAdapter` (or `MockNotificationAdapter`), and handles bounded retries.
