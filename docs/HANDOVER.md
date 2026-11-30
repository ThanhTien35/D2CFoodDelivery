# Teammate Handover Guide (V1.0)

This guide summarizes what the receiving teammate needs to run, demonstrate, and document **D2C Food Delivery V1.0**.

---

## 1. Repository & Clone Instructions
- Clone the private team repository (`main` branch) once published by the project owner:
  ```powershell
  git clone <PRIVATE_REPO_URL>
  cd D2CFoodDelivery
  ```
- Follow [SETUP.md](SETUP.md) and [CONFIGURATION.md](CONFIGURATION.md) for local setup.

---

## 2. Provided Out-of-Band (Not in Git)
The following items are shared separately by the project owner and must **never** be committed to Git:
- **Final FCM-Enabled Debug APK:** `D2CFoodDelivery_V1.0_FINAL_FCM.apk` (`14,318,666` bytes, SHA256 `60ef53b4abb023270afa92c6e6971f1ad0db9160c73fa205c66ec54576d298a7`, `FCM_REGISTRATION_ENABLED=true`, debug-signed).
- **Clean Source Archive:** `D2CFoodDelivery_V1.0_SOURCE.zip` (SHA256 `579937f42c7939c5fd3c7019603cc37c9b3a9b5f905d91aee01e9972072e1fc6`).
- **Firebase Access & Config:** Instructions to obtain `app/google-services.json` (mandatory for all Android builds) and, if testing live FCM, a local Firebase service-account JSON for `GOOGLE_APPLICATION_CREDENTIALS`.
- **AhaMove Staging Credentials:** Instructions for obtaining Staging `AHAMOVE_API_KEY` and `AHAMOVE_MOBILE` if demonstrating Staging delivery.
- **Selected Sanitized Verification Evidence.**

---

## 3. Demo Database & Notification Deduplication Rule
- **Use one dedicated persistent demo database** (e.g., `DATABASE_URL=sqlite:///./d2c_demo.db`).
- **Do not repeatedly delete/recreate the backend database** while keeping the same Android app install state: `NotificationDedupStore` on Android remembers seen notification IDs, so resetting auto-increment IDs on the backend can suppress legitimate notifications. (If you reset the demo DB, clear app data or reinstall on the emulator.)

---

## 4. Demo Login Identities
The Android app provides role-based demo login entry points:
- **Customer Portal:** Demo customer login (`Customer` role) to browse menu, configure sizes/toppings, apply vouchers, request shipping quotes, place orders, track delivery, rate, and reorder.
- **Merchant Portal:** Demo merchant login (`Merchant` role) to manage catalog/vouchers, configure store status & weekly/custom-date schedules, accept/reject orders (with simulated refund compensation), and dispatch/track deliveries.

---

## 5. Key Workflows Available for Demo
1. **Menu & Promotions:** Category browsing, size/topping customization, `PERCENT` & `FIXED` vouchers.
2. **Checkout & Shipping Quote:** Quote generation, transparent totals, simulated prepaid/COD checkout.
3. **Merchant Fulfillment & Store Schedules:** `OPEN`/`BUSY`/`CLOSED`, weekly schedule, date closures, custom date hours, order acceptance/rejection + automatic simulated refund.
4. **Delivery & Tracking:** Local mock delivery progression (`MOCK_DEMO`) or AhaMove Staging (`AHAMOVE_STAGING`), tracking timeline, rating, and 1-click reorder.

See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) before preparing demo scripts or final documentation.
