# D2C Food Delivery (V1.0 — Code Freeze)

A full-stack Direct-to-Consumer (D2C) food delivery application consisting of a native **Android** mobile app (Customer & Merchant portals in Kotlin + Jetpack Compose) and a **Python FastAPI** modular monolithic backend backed by SQLAlchemy and SQLite.

---

## 1. Project Overview

D2C Food Delivery supports an end-to-end food ordering, merchant fulfillment, delivery synchronization, and notification workflow:
- **Customer Portal:** Browse 10 Vietnamese dishes with 480×480 WebP photos, customize mandatory single-choice sizes and optional multiple toppings, apply percentage/fixed vouchers, request shipping quotes, place orders with simulated payment capture, track delivery status, submit 5-star ratings, and reorder past meals.
- **Merchant Portal:** Manage menu items/sizes/toppings/vouchers, configure store status (`OPEN`/`BUSY`/`CLOSED`), weekly schedules, date-specific closures, and date-specific custom opening/closing hours, accept or reject orders (with automatic simulated refund + idempotent voucher restoration), dispatch deliveries via AhaMove Staging or local mock mode, and track shipments.

---

## 2. Main Features

- **Menu & Promotions:** Categories, mandatory size selection, optional toppings, server-validated `PERCENT` and `FIXED` vouchers with minimum-order, expiry, and atomic usage-limit enforcement.
- **Checkout & Shipping Quote:** Server-side quote calculation with expiry and price-binding verification, duplicate checkout prevention, and transparent totals (vouchers apply to food subtotal, not shipping fee).
- **Merchant Processing:** Order acceptance/preparation notifications, special-note highlighting, rejection reason tracking, automatic simulated prepaid refund + manual refund reconciliation, and weekly + date-specific store operating schedules.
- **Delivery & Tracking:** AhaMove Staging integration (`AHAMOVE_STAGING`) and offline simulation (`MOCK_DEMO` / `MOCK_TEST`), bounded background delivery sync scheduler, webhook-to-scheduler handoff, transactional notification outbox, Firebase Cloud Messaging (FCM) push notifications, ratings, and 1-click reorder.

---

## 3. Technology Stack

- **Android:** Kotlin, Jetpack Compose (Material 3), MVVM + Repository + Coordinator pattern, Retrofit 2 / OkHttp, Firebase Cloud Messaging (`firebase-messaging`), Gradle `9.6.0`, `minSdk 24`, `compileSdk 37`, `targetSdk 37`.
- **Backend:** Python `3.11.9`, FastAPI, Uvicorn, SQLAlchemy, SQLite, Pydantic, HTTPX, `firebase-admin`, Pytest.

---

## 4. System Architecture Overview

```text
Android App (Customer & Merchant UI)
  ├── ViewModels / Repositories / Notification Coordinators
  ├── Retrofit HTTP (http://10.0.2.2:8000/ on Android Emulator)
  └── FirebaseMessagingService (FCM data/notification payload handling)
          │
          ▼
FastAPI Modular Monolith (backend/app/)
  ├── REST Routers (main.py, merchant_routes.py, store_routes.py,
  │                 delivery_routes.py, delivery_tracking_routes.py,
  │                 notification_routes.py, ahamove_webhook_routes.py)
  ├── Services & Adapters (services.py, payment_service.py, delivery_adapter.py,
  │                        ahamove_client.py, notification_service.py)
  ├── Background Workers (DeliverySyncScheduler, NotificationScheduler)
  └── SQLite + SQLAlchemy ORM
          │
          ├──► AhaMove Staging API (when DELIVERY_PROVIDER_MODE=AHAMOVE_STAGING)
          └──► Firebase Admin SDK (when NOTIFICATION_PROVIDER_MODE=FIREBASE)
```

---

## 5. Project Structure

- `app/` — Android application source, Compose UI screens, ViewModels, repositories, notification runtime, and JVM unit tests (`app/src/test/`).
- `backend/app/` — FastAPI modular monolith (`main.py`, `models.py`, `services.py`, `payment_*`, `delivery_*`, `ahamove_*`, `notification_*`, `store_*`).
- `backend/tests/` — Pytest automated test suite (`294` tests).
- `backend/.env.example` — Safe environment variable template.
- `docs/` — Technical setup, configuration, architecture, API reference, test summary, known limitations, and handover guides.

---

## 6. Quick Start

1. **Backend (Windows PowerShell from `backend/`):**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   Copy-Item .env.example .env
   # Set DELIVERY_PROVIDER_MODE=MOCK_DEMO in .env for offline local demo
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --timeout-keep-alive 30
   ```
2. **Android:**
   - Place your Firebase Android client `google-services.json` at `app/google-services.json` (required by the Google Services Gradle plugin for all builds).
   - Build local debug APK (`FCM_REGISTRATION_ENABLED=false`):
     ```powershell
     .\gradlew.bat :app:assembleDebug --no-daemon
     ```
   - Build FCM-enabled debug APK (`FCM_REGISTRATION_ENABLED=true`):
     ```powershell
     .\gradlew.bat :app:assembleDebug -PfcmRegistrationEnabled=true --no-daemon
     ```

See [docs/SETUP.md](docs/SETUP.md) and [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for complete instructions.

---

## 7. AhaMove and Firebase Integration

- **AhaMove:** Verified in `AHAMOVE_STAGING` (using the AhaMove Order Simulator). Production delivery (`AHAMOVE_PRODUCTION`) is guarded by `AHAMOVE_ALLOW_PRODUCTION=false` and has not been verified.
- **Firebase Cloud Messaging:** Uses a transactional `NotificationOutbox` + `NotificationScheduler` on the backend and `D2CFirebaseMessagingService` on Android. Do not commit `backend/.env`, `app/google-services.json`, or Firebase service-account JSON files.

---

## 8. Testing and Verification

- **Backend Full Regression:** `294` collected, `294` passed, `0` failed, `0` skipped (`pytest -v` in isolated `D2C_TEST_MODE=1` environment).
- **Android JVM Full Regression:** `106` executed, `106` passed, `0` failed, `0` skipped (`.\gradlew.bat :app:testDebugUnitTest --no-daemon`).
- **Total Automated Regression:** `400` passed.
- See [docs/TEST_SUMMARY.md](docs/TEST_SUMMARY.md) for details and verification scope.

---

## 9. Known Limitations

This is a university-demo V1.0 release, not production software. Key limitations include Staging-only AhaMove verification, Order Simulator delivery, simulated payment/refunds, local HTTP/SQLite/in-memory `QuoteStore`, and `NOT_TESTED` runtime smoke on the final FCM-enabled APK (`FCM_REGISTRATION_ENABLED=true`). See [docs/KNOWN_LIMITATIONS.md](docs/KNOWN_LIMITATIONS.md) for the full list of 16 documented limitations.

---

## 10. Technical Documentation Links

- [Setup Guide](docs/SETUP.md)
- [Configuration Reference](docs/CONFIGURATION.md)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [API Reference](docs/API_REFERENCE.md)
- [Test Summary](docs/TEST_SUMMARY.md)
- [Known Limitations](docs/KNOWN_LIMITATIONS.md)
- [Teammate Handover Guide](docs/HANDOVER.md)
