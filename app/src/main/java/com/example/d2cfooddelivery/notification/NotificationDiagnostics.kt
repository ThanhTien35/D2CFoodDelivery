package com.example.d2cfooddelivery.notification

import android.util.Log
import com.example.d2cfooddelivery.BuildConfig
import java.security.MessageDigest

enum class NotificationDiagnosticEvent {
    FCM_MESSAGE_RECEIVED,
    PAYLOAD_INVALID,
    SESSION_INACTIVE,
    RECIPIENT_MISMATCH,
    INSTALLATION_MISMATCH,
    BINDING_VERSION_MISMATCH,
    SESSION_CHANGED_DURING_PROCESSING,
    DUPLICATE_NOTIFICATION,
    PERMISSION_DENIED,
    NOTIFICATION_PUBLISHED,
    PUBLICATION_FAILED
}

data class NotificationDiagnosticRecord(
    val event: NotificationDiagnosticEvent,
    val eventType: String? = null,
    val role: String? = null,
    val correlationFingerprint: String = "none",
    val reason: String? = null
) {
    fun formatLogLine(): String = buildString {
        append("event=").append(event.name)
        if (!eventType.isNullOrBlank()) append(" type=").append(eventType)
        if (!role.isNullOrBlank()) append(" role=").append(role)
        append(" id_fp=").append(correlationFingerprint)
        if (!reason.isNullOrBlank()) append(" reason=").append(reason)
    }
}

interface NotificationDiagnosticSink {
    fun record(record: NotificationDiagnosticRecord)
}

object NoOpNotificationDiagnosticSink : NotificationDiagnosticSink {
    override fun record(record: NotificationDiagnosticRecord) = Unit
}

class LogcatNotificationDiagnosticSink(
    private val isDebug: Boolean = BuildConfig.DEBUG
) : NotificationDiagnosticSink {
    override fun record(record: NotificationDiagnosticRecord) {
        if (!isDebug) return
        val msg = record.formatLogLine()
        when (record.event) {
            NotificationDiagnosticEvent.FCM_MESSAGE_RECEIVED,
            NotificationDiagnosticEvent.NOTIFICATION_PUBLISHED -> Log.d(NotificationDiagnostics.TAG, msg)
            else -> Log.w(NotificationDiagnostics.TAG, msg)
        }
    }
}

object NotificationDiagnostics {
    const val TAG = "D2CNotification"

    fun fingerprint(rawId: String?): String {
        val trimmed = rawId?.trim().orEmpty()
        if (trimmed.isEmpty()) return "none"
        val digest = MessageDigest.getInstance("SHA-256").digest(trimmed.toByteArray(Charsets.UTF_8))
        val hex = digest.take(6).joinToString("") { "%02x".format(it) }
        return "sha256:$hex"
    }
}
