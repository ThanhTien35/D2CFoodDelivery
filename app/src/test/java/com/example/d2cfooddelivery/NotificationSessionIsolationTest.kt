package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.notification.InMemoryDedupStorage
import com.example.d2cfooddelivery.notification.InMemorySessionStorage
import com.example.d2cfooddelivery.notification.NotificationChannels
import com.example.d2cfooddelivery.notification.NotificationDedupStore
import com.example.d2cfooddelivery.notification.NotificationPayload
import com.example.d2cfooddelivery.notification.NotificationPublisher
import com.example.d2cfooddelivery.notification.NotificationRole
import com.example.d2cfooddelivery.notification.NotificationSessionStore
import com.example.d2cfooddelivery.notification.NotificationSystemSink
import com.example.d2cfooddelivery.notification.PublishOutcome
import org.junit.Assert.assertEquals
import org.junit.Test

class NotificationSessionIsolationTest {

    private fun msg(
        nid: String,
        role: String,
        recipientId: String,
        eventType: String,
        installationId: String = "inst-iso-1",
        bindingVersion: Int = 1
    ): Map<String, String> = mapOf(
        "schema_version" to "2",
        "notification_id" to nid,
        "event_id" to "ev-$nid",
        "event_type" to eventType,
        "order_id" to "1",
        "recipient_role" to role,
        "intended_recipient_id" to recipientId,
        "installation_id" to installationId,
        "binding_version" to bindingVersion.toString(),
        "channel_id" to if (role == "MERCHANT") NotificationChannels.CHANNEL_MERCHANT_ORDERS else NotificationChannels.CHANNEL_CUSTOMER_UPDATES,
        "title" to "Title",
        "body" to "Body"
    )

    @Test
    fun `D06 to D11 wrong recipient wrong role logged-out and account switch suppressed`() {
        val session = NotificationSessionStore(InMemorySessionStorage()) { "inst-iso-1" }
        val dedup = NotificationDedupStore(InMemoryDedupStorage())
        val published = mutableListOf<NotificationPayload>()
        val sink = object : NotificationSystemSink {
            override fun canPostNotifications(): Boolean = true
            override fun publish(payload: NotificationPayload) { published.add(payload) }
            override fun clearAll() {}
        }
        val pub = NotificationPublisher(session, dedup, sink)

        // D09: Logged-out notification suppressed
        assertEquals(
            PublishOutcome.SUPPRESSED_UNAUTHENTICATED,
            pub.processIncomingData(msg("n1", "CUSTOMER", "customer-demo", "ORDER_ACCEPTED"))
        )

        // D06 & D08: Logged in as customer-demo -> wrong customer and wrong role suppressed
        session.beginSession("customer-demo", NotificationRole.CUSTOMER)
        assertEquals(
            PublishOutcome.SUPPRESSED_RECIPIENT_MISMATCH,
            pub.processIncomingData(msg("n2", "CUSTOMER", "other-customer", "ORDER_ACCEPTED"))
        )
        assertEquals(
            PublishOutcome.SUPPRESSED_RECIPIENT_MISMATCH,
            pub.processIncomingData(msg("n3", "MERCHANT", "merchant-demo", "ORDER_CREATED"))
        )

        // D07 & D10: Switch to merchant-demo -> old customer notification suppressed
        session.beginSession("merchant-demo", NotificationRole.MERCHANT)
        assertEquals(
            PublishOutcome.SUPPRESSED_RECIPIENT_MISMATCH,
            pub.processIncomingData(msg("n4", "CUSTOMER", "customer-demo", "ORDER_ACCEPTED"))
        )

        // D11: Logout suppresses subsequent notifications
        session.invalidateSessionForLogout()
        assertEquals(
            PublishOutcome.SUPPRESSED_UNAUTHENTICATED,
            pub.processIncomingData(msg("n5", "MERCHANT", "merchant-demo", "ORDER_CREATED"))
        )
        assertEquals(0, published.size)
    }
}
