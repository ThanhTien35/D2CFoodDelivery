# Test Summary (Code Freeze V1.0)

## 1. Final Automated Regression Results
- **Backend Full Regression (`P10-FIX-02 & P10-B-RESUME`):**
  - `294` collected, **`294` passed**, `0` failed, `0` skipped, exit code `0`.
- **Android JVM Full Regression (`P10-B`, reused after hash verification):**
  - `106` executed across `31` suites, **`106` passed**, `0` failed, `0` skipped, exit code `0`.
  - *Note:* JVM unit tests verify ViewModels, repositories, mappers, state logic, and payload parsing; they are not Android instrumentation tests.
- **Total Automated Regression:** **`400` passed, `0` failed**.

---

## 2. Running Tests Safely (Isolated Database)
Always run backend tests with `D2C_TEST_MODE=1` and never point `DATABASE_URL` at `backend/d2c_food.db`:
```powershell
cd backend
$env:D2C_TEST_MODE = "1"
$env:DATABASE_URL = "sqlite:///./pytest_isolated.db"
.\.venv\Scripts\python.exe -m pytest -v
```

Android JVM unit tests (from repo root):
```powershell
.\gradlew.bat :app:testDebugUnitTest --no-daemon
```

---

## 3. Additional Verification Scope
- **Real AhaMove Staging:** Verified in `P08-V2B` (real Staging quote, shipment creation, Order Simulator transitions).
- **Real FCM Reception:** Previously verified in `P08-V1` / `P08-V2A`; full end-to-end delivery push lifecycle not completely observed on-device.
- **Local Automatic Sync & Webhook Handoff:** Verified locally with `httpx.MockTransport` in `P10-FIX-01` and `P10-FIX-02` (`0` duplicate tracking events, terminal `DELIVERED` exclusion confirmed).
- **Final FCM-Enabled APK (`FCM_REGISTRATION_ENABLED=true`):** Built and statically inspected (`apksigner` v2 verified, `0` secret hits); runtime smoke remains `NOT_TESTED` pending external network isolation.

---

## 4. Assignment Traceability Summary
- **Group 1 (Menu & Promotions):** Regression + local runtime verified.
- **Group 2 (Customer & Checkout):** Regression + previous real Staging quote verified.
- **Group 3 (Merchant Processing):** Regression + simulated payment/refund verified; audible bell not independently verified.
- **Group 4 (Delivery):** Previous real Staging verified; driver phone/plate missing in historical Staging responses.
- **Group 5 (Tracking & Post-Purchase):** Local auto-sync/webhook handoff + rating/reorder verified; live external webhook & full device FCM lifecycle partial.
