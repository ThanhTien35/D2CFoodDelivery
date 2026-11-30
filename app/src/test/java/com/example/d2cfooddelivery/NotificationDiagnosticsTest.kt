package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.notification.InMemoryDedupStorage
import com.example.d2cfooddelivery.notification.InMemorySessionStorage
import com.example.d2cfooddelivery.notification.NotificationChannels
import com.example.d2cfooddelivery.notification.NotificationDedupStore
import com.example.d2cfooddelivery.notification.NotificationDiagnosticEvent
import com.example.d2cfooddelivery.notification.NotificationDiagnosticRecord
import com.example.d2cfooddelivery.notification.NotificationDiagnosticSink
import com.example.d2cfooddelivery.notification.NotificationDiagnostics
import com.example.d2cfooddelivery.notification.NotificationPayload
import com.example.d2cfooddelivery.notification.NotificationPublisher
import com.example.d2cfooddelivery.notification.NotificationRole
import com.example.d2cfooddelivery.notification.NotificationSessionStore
import com.example.d2cfooddelivery.notification.NotificationSystemSink
import com.example.d2cfooddelivery.notification.PublishOutcome
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

private class RecordingDiagSink : NotificationDiagnosticSink {
    val records = mutableListOf<NotificationDiagnosticRecord>()
    override fun record(record: NotificationDiagnosticRecord) {
        records.add(record)
    }
}

private class DiagnosticFakeSystemSink(
    var permissionGranted: Boolean = true,
    var throwOnPublish: Boolean = false
) : NotificationSystemSink {
    val published = mutableListOf<NotificationPayload>()
    override fun canPostNotifications(): Boolean = permissionGranted
    override fun publish(payload: NotificationPayload) {
        if (throwOnPublish) throw SecurityException("Permission revoked")
        published.add(payload)
    }
    override fun clearAll() = Unit
}

class NotificationDiagnosticsTest {

    private fun validData(
        nid: String = "5ab8488c-d9c9-51fb-91dd-de2574828c9f",
        role: String = "MERCHANT",
        recipientId: String = "merchant-demo",
        installationId: String = "6e870395-b1d2-45a9-ab95-b2f690afc9a8",
        bindingVersion: Int = 1
    ): Map<String, String> = mapOf(
        "schema_version" to "2",
        "notification_id" to nid,
        "event_id" to "shipment:1:te:2:$role",
        "event_type" to "SHIPMENT_CANCELLED",
        "order_id" to "1",
        "shipment_id" to "1",
        "recipient_role" to role,
        "intended_recipient_id" to recipientId,
        "installation_id" to installationId,
        "binding_version" to bindingVersion.toString(),
        "channel_id" to NotificationChannels.CHANNEL_MERCHANT_ORDERS,
        "title" to "Secret Title Should Not Log",
        "body" to "Secret Body Phone 0901234567"
    )

    @Test
    fun `N01 N07 N10 valid publish and duplicate suppression diagnostics redact sensitive fields`() {
        val session = NotificationSessionStore(InMemorySessionStorage()) { "6e870395-b1d2-45a9-ab95-b2f690afc9a8" }
        session.beginSession("merchant-demo", NotificationRole.MERCHANT)
        val bv = session.snapshot().bindingVersion
        val diag = RecordingDiagSink()
        val pub = NotificationPublisher(session, NotificationDedupStore(InMemoryDedupStorage()), DiagnosticFakeSystemSink(), diag)

        assertEquals(PublishOutcome.PUBLISHED, pub.processIncomingData(validData(bindingVersion = bv)))
        assertEquals(NotificationDiagnosticEvent.NOTIFICATION_PUBLISHED, diag.records.last().event)

        // N10: ensure no raw title, body, installationId, or raw notificationId appears in formatted log
        val logLine = diag.records.last().formatLogLine()
        assertFalse(logLine.contains("Secret Title"))
        assertFalse(logLine.contains("0901234567"))
        assertFalse(logLine.contains("5ab8488c-d9c9"))
        assertFalse(logLine.contains("6e870395-b1d2"))
        assertTrue(logLine.contains("id_fp=sha256:"))
        assertEquals("none", NotificationDiagnostics.fingerprint(null))

        // N07: duplicate
        assertEquals(PublishOutcome.SUPPRESSED_DUPLICATE, pub.processIncomingData(validData(bindingVersion = bv)))
        assertEquals(NotificationDiagnosticEvent.DUPLICATE_NOTIFICATION, diag.records.last().event)
    }

    @Test
    fun `N02 to N06 N08 N09 suppression and failure reasons are explicitly recorded`() {
        val diag = RecordingDiagSink()
        val session = NotificationSessionStore(InMemorySessionStorage()) { "6e870395-b1d2-45a9-ab95-b2f690afc9a8" }
        val dedup = NotificationDedupStore(InMemoryDedupStorage())
        val sink = DiagnosticFakeSystemSink()
        val pub = NotificationPublisher(session, dedup, sink, diag)

        // N02: invalid payload
        assertEquals(PublishOutcome.SUPPRESSED_INVALID_PAYLOAD, pub.processIncomingData(mapOf("schema_version" to "1")))
        assertEquals(NotificationDiagnosticEvent.PAYLOAD_INVALID, diag.records.last().event)

        // N03: logged out
        assertEquals(PublishOutcome.SUPPRESSED_UNAUTHENTICATED, pub.processIncomingData(validData()))
        assertEquals(NotificationDiagnosticEvent.SESSION_INACTIVE, diag.records.last().event)

        // N04: recipient mismatch
        session.beginSession("customer-demo", NotificationRole.CUSTOMER)
        assertEquals(
            PublishOutcome.SUPPRESSED_RECIPIENT_MISMATCH,
            pub.processIncomingData(validData(bindingVersion = session.snapshot().bindingVersion))
        )
        assertEquals(NotificationDiagnosticEvent.RECIPIENT_MISMATCH, diag.records.last().event)

        // N05: installation mismatch
        session.beginSession("merchant-demo", NotificationRole.MERCHANT)
        val bv = session.snapshot().bindingVersion
        assertEquals(
            PublishOutcome.SUPPRESSED_RECIPIENT_MISMATCH,
            pub.processIncomingData(validData(installationId = "other-install", bindingVersion = bv))
        )
        assertEquals(NotificationDiagnosticEvent.INSTALLATION_MISMATCH, diag.records.last().event)

        // N06: binding version mismatch
        assertEquals(
            PublishOutcome.SUPPRESSED_RECIPIENT_MISMATCH,
            pub.processIncomingData(validData(bindingVersion = 99))
        )
        assertEquals(NotificationDiagnosticEvent.BINDING_VERSION_MISMATCH, diag.records.last().event)

        // N08: permission denied
        sink.permissionGranted = false
        assertEquals(PublishOutcome.SUPPRESSED_PERMISSION_DENIED, pub.processIncomingData(validData(bindingVersion = bv)))
        assertEquals(NotificationDiagnosticEvent.PERMISSION_DENIED, diag.records.last().event)

        // N09: publication exception
        sink.permissionGranted = true
        sink.throwOnPublish = true
        assertEquals(
            PublishOutcome.SUPPRESSED_PERMISSION_DENIED,
            pub.processIncomingData(validData(nid = "nid-exc", bindingVersion = bv))
        )
        assertEquals(NotificationDiagnosticEvent.PUBLICATION_FAILED, diag.records.last().event)
    }
}
