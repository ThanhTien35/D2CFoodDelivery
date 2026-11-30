# Configuration Reference

Never commit `backend/.env`, `app/google-services.json`, or Firebase service-account JSON files to Git. Copy `backend/.env.example` to `backend/.env` and configure one of the modes below.

---

## Mode A — Local Simulated Delivery (Offline Demo)
No external API credentials or live shipments required:
- `DELIVERY_PROVIDER_MODE=MOCK_DEMO`
- `AHAMOVE_ALLOW_PRODUCTION=false`
- `NOTIFICATION_PROVIDER_MODE=DISABLED`
- `AHAMOVE_WEBHOOK_ENABLED=false`
- `AHAMOVE_POLLING_ENABLED=false`
- `NOTIFICATION_POLLING_ENABLED=false`
- `DATABASE_URL=sqlite:///./d2c_demo.db`

---

## Mode B — AhaMove Staging
Creates and tracks sandbox shipments in AhaMove Staging (`https://partner-apistg.ahamove.com`):
- `DELIVERY_PROVIDER_MODE=AHAMOVE_STAGING`
- `AHAMOVE_ALLOW_PRODUCTION=false` *(keep `false`; never enable production delivery)*
- `AHAMOVE_API_KEY=<staging-api-key>`
- `AHAMOVE_MOBILE=<registered-staging-phone>`
- `AHAMOVE_SERVICE_GROUP=BIKE`
- `AHAMOVE_CONNECT_TIMEOUT_SECONDS=5.0`, `AHAMOVE_READ_TIMEOUT_SECONDS=15.0`
- `STORE_PICKUP_NAME`, `STORE_PICKUP_PHONE`, `STORE_PICKUP_ADDRESS`, `STORE_PICKUP_LAT`, `STORE_PICKUP_LNG`
- `AHAMOVE_POLLING_ENABLED=true` (optional bounded sync polling; `AHAMOVE_POLLING_INTERVAL_SECONDS`, `AHAMOVE_POLLING_BATCH_SIZE`, `AHAMOVE_SYNC_MIN_INTERVAL_SECONDS`, `AHAMOVE_SYNC_BACKOFF_MAX_SECONDS`)
- `AHAMOVE_WEBHOOK_ENABLED=true` / `AHAMOVE_WEBHOOK_AUTH_MODE=BEARER_TOKEN` / `AHAMOVE_WEBHOOK_SECRET=<separate-webhook-secret>`

---

## Mode C — Firebase-Enabled Notifications (FCM)
- **Android Build:** Build with `-PfcmRegistrationEnabled=true` and provide `app/google-services.json` (Firebase Android client configuration). Grant `POST_NOTIFICATIONS` permission on Android 13+.
- **Backend Env Vars:**
  - `NOTIFICATION_PROVIDER_MODE=FIREBASE`
  - `FIREBASE_PROJECT_ID=<firebase-project-id>`
  - `GOOGLE_APPLICATION_CREDENTIALS=<path-to-service-account.json>` *(keep outside repo; never commit)*
  - `NOTIFICATION_DEMO_REGISTRATION_ENABLED=true`
  - `NOTIFICATION_POLLING_ENABLED=true` (`NOTIFICATION_POLL_INTERVAL_SECONDS`, `NOTIFICATION_BATCH_SIZE`, `NOTIFICATION_MAX_ATTEMPTS`, `NOTIFICATION_RETRY_BASE_SECONDS`, `NOTIFICATION_RETRY_MAX_SECONDS`, `NOTIFICATION_PROCESSING_LEASE_SECONDS`)

> **Client Config vs Service-Account Key:**  
> `app/google-services.json` is the Android Firebase client configuration (needed to build the app). `GOOGLE_APPLICATION_CREDENTIALS` points to a private Firebase Admin SDK service-account JSON used only by the Backend server to send FCM messages. Obtain both separately through authorized project access.
