package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.notification.NotificationChannels
import com.example.d2cfooddelivery.notification.NotificationEventType
import com.example.d2cfooddelivery.notification.NotificationPayload
import com.example.d2cfooddelivery.notification.NotificationRole
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationPayloadTest {

    private fun baseData(): MutableMap<String, String> = mutableMapOf(
        "schema_version" to "2",
        "notification_id" to "notif-123",
        "event_id" to "order:1:accepted",
        "event_type" to "ORDER_ACCEPTED",
        "order_id" to "1",
        "recipient_role" to "CUSTOMER",
        "intended_recipient_id" to "customer-demo",
        "installation_id" to "inst-uuid-1",
        "binding_version" to "1",
        "channel_id" to NotificationChannels.CHANNEL_CUSTOMER_UPDATES,
        "title" to "Quán đã nhận đơn",
        "body" to "Đơn hàng của bạn đang được chuẩn bị."
    )

    @Test
    fun `P01 P02 P03 valid customer merchant and dual-role shipment cancelled payloads`() {
        val custRes = NotificationPayload.parse(baseData())
        assertTrue(custRes.isSuccess)
        assertEquals(NotificationEventType.ORDER_ACCEPTED, custRes.getOrThrow().eventType)

        val merchData = baseData().apply {
            this["event_type"] = "ORDER_CREATED"
            this["recipient_role"] = "MERCHANT"
            this["intended_recipient_id"] = "merchant-demo"
            this["channel_id"] = NotificationChannels.CHANNEL_MERCHANT_ORDERS
        }
        assertTrue(NotificationPayload.parse(merchData).isSuccess)

        val cancelCust = baseData().apply {
            this["event_type"] = "SHIPMENT_CANCELLED"
            this["shipment_id"] = "10"
        }
        assertTrue(NotificationPayload.parse(cancelCust).isSuccess)

        val cancelMerch = merchData.apply {
            this["event_type"] = "SHIPMENT_CANCELLED"
            this["shipment_id"] = "10"
        }
        val parsedMerchCancel = NotificationPayload.parse(cancelMerch).getOrThrow()
        assertEquals(NotificationRole.MERCHANT, parsedMerchCancel.recipientRole)
        assertEquals(10, parsedMerchCancel.shipmentId)
    }

    @Test
    fun `P04 to P09 invalid schema ids events roles and channel-role mismatch rejected`() {
        assertTrue(NotificationPayload.parse(baseData().apply { this["schema_version"] = "1" }).isFailure)
        assertTrue(NotificationPayload.parse(baseData().apply { remove("notification_id") }).isFailure)
        assertTrue(NotificationPayload.parse(baseData().apply { this["order_id"] = "abc" }).isFailure)
        assertTrue(NotificationPayload.parse(baseData().apply { this["event_type"] = "UNKNOWN_FUTURE_EVENT" }).isFailure)
        assertTrue(NotificationPayload.parse(baseData().apply { this["recipient_role"] = "ADMIN" }).isFailure)
        // ORDER_CREATED sent to CUSTOMER must fail
        assertTrue(NotificationPayload.parse(baseData().apply { this["event_type"] = "ORDER_CREATED" }).isFailure)
        // Wrong channel for CUSTOMER role must fail
        assertTrue(
            NotificationPayload.parse(
                baseData().apply { this["channel_id"] = NotificationChannels.CHANNEL_MERCHANT_ORDERS }
            ).isFailure
        )
    }

    @Test
    fun `refund notification events parse for CUSTOMER and reject MERCHANT`() {
        listOf("REFUND_PENDING", "REFUND_COMPLETED", "REFUND_FAILED").forEach { evt ->
            val custRes = NotificationPayload.parse(baseData().apply { this["event_type"] = evt })
            assertTrue("Expected $evt to parse for CUSTOMER", custRes.isSuccess)
            assertEquals(NotificationRole.CUSTOMER, custRes.getOrThrow().recipientRole)

            val merchRes = NotificationPayload.parse(
                baseData().apply {
                    this["event_type"] = evt
                    this["recipient_role"] = "MERCHANT"
                    this["intended_recipient_id"] = "merchant-demo"
                    this["channel_id"] = NotificationChannels.CHANNEL_MERCHANT_ORDERS
                }
            )
            assertTrue("Expected $evt to reject MERCHANT", merchRes.isFailure)
        }
    }
}
