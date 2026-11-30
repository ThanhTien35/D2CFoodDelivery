# Known Limitations (V1.0)

1. **AhaMove Staging Only:** Real AhaMove integration was verified in Staging (`AHAMOVE_STAGING`), not Production.
2. **Order Simulator Delivery:** Successful real Staging delivery used the AhaMove Order Simulator rather than a physical driver.
3. **Driver Phone & Vehicle Plate:** Historical AhaMove Staging responses did not populate driver phone or vehicle plate fields.
4. **Synthetic Local Scheduler & Webhook Verification:** Automatic `DeliverySyncScheduler` loop and webhook-to-scheduler handoff were verified locally using synthetic provider responses (`httpx.MockTransport`).
5. **Live External Webhook:** Live internet-facing webhook delivery from AhaMove to a public endpoint was not verified.
6. **Partial Live Delivery FCM Lifecycle:** Actual FCM reception was verified in prior phases, but a complete successful delivery lifecycle did not demonstrate all expected notifications on-device.
7. **Physical Vibration & Audible Bell:** Physical device vibration and audible Merchant bell were not independently verified.
8. **Cross-Database Notification Identity Collisions:** Android `NotificationDedupStore` persists seen notification keys on-device; resetting/replacing the backend SQLite database while keeping the same app install can cause auto-increment ID collisions that suppress legitimate notifications.
9. **Partial Ambiguous Checkout Recovery:** Duplicate checkout prevention is enforced, while UX recovery for ambiguous network timeouts remains partial.
10. **Simulated Payment & Refund:** Payment capture and refund compensation are explicitly simulated (no real payment gateway or monetary settlement).
11. **Uncapped Manual Simulated Refund Retry:** Manual simulated refund retry (`POST /merchant/orders/{order_id}/refund/reconcile`) has no maximum attempt cap.
12. **Demo Authentication:** Uses demo user identities without production-grade authentication or authorization.
13. **Local HTTP:** Backend runs over local HTTP (`127.0.0.1:8000` / `10.0.2.2:8000`).
14. **SQLite & In-Memory `QuoteStore`:** Single-worker SQLite deployment with an in-memory `QuoteStore` (not suitable for multi-worker horizontal scaling).
15. **Emulator-Specific Backend URL:** Android client targets `http://10.0.2.2:8000/` for Android Emulator host loopback.
16. **Final Enabled APK Runtime Smoke Outstanding:** The final FCM-enabled APK (`FCM_REGISTRATION_ENABLED=true`, SHA256 `60ef53b4abb023270afa92c6e6971f1ad0db9160c73fa205c66ec54576d298a7`) passed static inspection and signature verification, but runtime smoke remains `NOT_TESTED` pending a separately authorized demo session with external network isolation.
