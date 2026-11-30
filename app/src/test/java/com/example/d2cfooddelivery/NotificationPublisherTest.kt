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
import org.junit.Assert.assertFalse
import org.junit.Test

private class FakeSink(var permissionGranted: Boolean = true) : NotificationSystemSink {
    val published = mutableListOf<NotificationPayload>()
    var cleared = 0
    var onBeforeCheck: (() -> Unit)? = null

    override fun canPostNotifications(): Boolean = permissionGranted
    override fun publish(payload: NotificationPayload) {
        published.add(payload)
    }
    override fun clearAll() {
        cleared++
    }
}

class NotificationPublisherTest {

    private fun sampleMap(
        nid: String = "nid-1",
        role: String = "CUSTOMER",
        recipientId: String = "customer-demo",
        installationId: String = "inst-uuid-1",
        bindingVersion: Int = 1,
        eventType: String = "SHIPMENT_CANCELLED",
        title: String = "Vận đơn đã hủy",
        body: String = "Vận chuyển chưa thành công. Vui lòng kiểm tra trạng thái đơn hàng."
    ): Map<String, String> = mapOf(
        "schema_version" to "2",
        "notification_id" to nid,
        "event_id" to "shipment:1:te:2:$role",
        "event_type" to eventType,
        "order_id" to "1",
        "shipment_id" to "1",
        "recipient_role" to role,
        "intended_recipient_id" to recipientId,
        "installation_id" to installationId,
        "binding_version" to bindingVersion.toString(),
        "channel_id" to if (role == "MERCHANT") NotificationChannels.CHANNEL_MERCHANT_ORDERS else NotificationChannels.CHANNEL_CUSTOMER_UPDATES,
        "title" to title,
        "body" to body
    )

    @Test
    fun `N01 N02 N03 N04 N09 channel routing permission denial and non-misleading copy`() {
        val session = NotificationSessionStore(InMemorySessionStorage()) { "inst-uuid-1" }
        val dedup = NotificationDedupStore(InMemoryDedupStorage())
        val sink = FakeSink(permissionGranted = false)
        val pub = NotificationPublisher(session, dedup, sink)

        session.beginSession("customer-demo", NotificationRole.CUSTOMER)
        // N03: Permission denied suppressed cleanly without crash
        assertEquals(PublishOutcome.SUPPRESSED_PERMISSION_DENIED, pub.processIncomingData(sampleMap()))
        assertEquals(0, sink.published.size)

        // N04 & N01 & N09: Permission granted publishes to Customer channel, copy does not claim food order cancelled
        sink.permissionGranted = true
        assertEquals(PublishOutcome.PUBLISHED, pub.processIncomingData(sampleMap()))
        assertEquals(NotificationChannels.CHANNEL_CUSTOMER_UPDATES, sink.published.single().channelId)
        assertFalse(sink.published.single().body.contains("hoàn tiền"))

        // N02: Merchant channel
        session.beginSession("merchant-demo", NotificationRole.MERCHANT)
        assertEquals(
            PublishOutcome.PUBLISHED,
            pub.processIncomingData(
                sampleMap(nid = "nid-2", role = "MERCHANT", recipientId = "merchant-demo", bindingVersion = 2, eventType = "ORDER_CREATED")
            )
        )
        assertEquals(NotificationChannels.CHANNEL_MERCHANT_ORDERS, sink.published.last().channelId)
    }
}
