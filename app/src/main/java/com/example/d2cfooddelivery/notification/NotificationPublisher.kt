package com.example.d2cfooddelivery.notification

import android.Manifest
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.example.d2cfooddelivery.MainActivity
import com.example.d2cfooddelivery.R

enum class PublishOutcome {
    PUBLISHED,
    SUPPRESSED_INVALID_PAYLOAD,
    SUPPRESSED_UNAUTHENTICATED,
    SUPPRESSED_RECIPIENT_MISMATCH,
    SUPPRESSED_DUPLICATE,
    SUPPRESSED_PERMISSION_DENIED,
    SUPPRESSED_SESSION_CHANGED
}

interface NotificationSystemSink {
    fun canPostNotifications(): Boolean
    fun publish(payload: NotificationPayload)
    fun clearAll()
}

class AndroidNotificationSystemSink(private val context: Context) : NotificationSystemSink {
    override fun canPostNotifications(): Boolean {
        val manager = NotificationManagerCompat.from(context)
        if (!manager.areNotificationsEnabled()) return false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            return ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
                PackageManager.PERMISSION_GRANTED
        }
        return true
    }

    override fun publish(payload: NotificationPayload) {
        NotificationChannels.ensureChannels(context)
        val intent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP
            putExtra(EXTRA_ORDER_ID, payload.orderId)
            putExtra(EXTRA_RECIPIENT_ROLE, payload.recipientRole.name)
            putExtra(EXTRA_RECIPIENT_ID, payload.intendedRecipientId)
        }
        val pendingIntent = PendingIntent.getActivity(
            context,
            payload.orderId,
            intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )

        val notification = NotificationCompat.Builder(context, payload.channelId)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(payload.title)
            .setContentText(payload.body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(payload.body))
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
            .setAutoCancel(true)
            .setContentIntent(pendingIntent)
            .build()

        try {
            NotificationManagerCompat.from(context)
                .notify("d2c_notif_${payload.eventId}", payload.notificationId.hashCode(), notification)
        } catch (_: SecurityException) {
            // Permission revoked concurrently; degrade gracefully
        }
    }

    override fun clearAll() {
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as? NotificationManager
        manager?.cancelAll()
    }

    companion object {
        const val EXTRA_ORDER_ID = "extra_notification_order_id"
        const val EXTRA_RECIPIENT_ROLE = "extra_notification_recipient_role"
        const val EXTRA_RECIPIENT_ID = "extra_notification_recipient_id"
    }
}

class NotificationPublisher(
    private val sessionStore: NotificationSessionStore,
    private val dedupStore: NotificationDedupStore,
    private val sink: NotificationSystemSink,
    private val diagnosticSink: NotificationDiagnosticSink = NoOpNotificationDiagnosticSink
) {
    private val publishLock = Any()

    fun processIncomingData(rawData: Map<String, String>): PublishOutcome {
        val rawFp = NotificationDiagnostics.fingerprint(rawData["notification_id"] ?: rawData["event_id"])
        val payload = NotificationPayload.parse(rawData).getOrElse { err ->
            diagnosticSink.record(
                NotificationDiagnosticRecord(
                    event = NotificationDiagnosticEvent.PAYLOAD_INVALID,
                    eventType = rawData["event_type"]?.take(32),
                    role = rawData["recipient_role"]?.take(16),
                    correlationFingerprint = rawFp,
                    reason = err::class.java.simpleName
                )
            )
            return PublishOutcome.SUPPRESSED_INVALID_PAYLOAD
        }

        val payloadFp = NotificationDiagnostics.fingerprint(payload.notificationId)
        synchronized(publishLock) {
            val initialSnap = sessionStore.snapshot()
            if (!initialSnap.isLoggedIn) {
                diagnosticSink.record(
                    NotificationDiagnosticRecord(
                        event = NotificationDiagnosticEvent.SESSION_INACTIVE,
                        eventType = payload.eventType.name,
                        role = payload.recipientRole.name,
                        correlationFingerprint = payloadFp,
                        reason = "LOGGED_OUT"
                    )
                )
                return PublishOutcome.SUPPRESSED_UNAUTHENTICATED
            }
            if (!initialSnap.matchesRecipient(payload.recipientRole, payload.intendedRecipientId)) {
                diagnosticSink.record(
                    NotificationDiagnosticRecord(
                        event = NotificationDiagnosticEvent.RECIPIENT_MISMATCH,
                        eventType = payload.eventType.name,
                        role = payload.recipientRole.name,
                        correlationFingerprint = payloadFp,
                        reason = "ROLE_OR_PRINCIPAL_MISMATCH"
                    )
                )
                return PublishOutcome.SUPPRESSED_RECIPIENT_MISMATCH
            }
            if (initialSnap.installationId != payload.installationId) {
                diagnosticSink.record(
                    NotificationDiagnosticRecord(
                        event = NotificationDiagnosticEvent.INSTALLATION_MISMATCH,
                        eventType = payload.eventType.name,
                        role = payload.recipientRole.name,
                        correlationFingerprint = payloadFp,
                        reason = "INSTALLATION_ID_MISMATCH"
                    )
                )
                return PublishOutcome.SUPPRESSED_RECIPIENT_MISMATCH
            }
            if (initialSnap.bindingVersion != payload.bindingVersion) {
                diagnosticSink.record(
                    NotificationDiagnosticRecord(
                        event = NotificationDiagnosticEvent.BINDING_VERSION_MISMATCH,
                        eventType = payload.eventType.name,
                        role = payload.recipientRole.name,
                        correlationFingerprint = payloadFp,
                        reason = "expected=${initialSnap.bindingVersion},actual=${payload.bindingVersion}"
                    )
                )
                return PublishOutcome.SUPPRESSED_RECIPIENT_MISMATCH
            }
            if (!sink.canPostNotifications()) {
                diagnosticSink.record(
                    NotificationDiagnosticRecord(
                        event = NotificationDiagnosticEvent.PERMISSION_DENIED,
                        eventType = payload.eventType.name,
                        role = payload.recipientRole.name,
                        correlationFingerprint = payloadFp,
                        reason = "POST_NOTIFICATIONS_OR_CHANNEL_DISABLED"
                    )
                )
                return PublishOutcome.SUPPRESSED_PERMISSION_DENIED
            }
            if (!dedupStore.tryAcquire(payload.notificationId)) {
                diagnosticSink.record(
                    NotificationDiagnosticRecord(
                        event = NotificationDiagnosticEvent.DUPLICATE_NOTIFICATION,
                        eventType = payload.eventType.name,
                        role = payload.recipientRole.name,
                        correlationFingerprint = payloadFp,
                        reason = "ALREADY_CONSUMED"
                    )
                )
                return PublishOutcome.SUPPRESSED_DUPLICATE
            }

            // Revalidate session identity & binding immediately before publishing
            val finalSnap = sessionStore.snapshot()
            if (finalSnap.sessionGeneration != initialSnap.sessionGeneration ||
                !finalSnap.matchesRecipient(payload.recipientRole, payload.intendedRecipientId) ||
                finalSnap.installationId != payload.installationId ||
                finalSnap.bindingVersion != payload.bindingVersion
            ) {
                diagnosticSink.record(
                    NotificationDiagnosticRecord(
                        event = NotificationDiagnosticEvent.SESSION_CHANGED_DURING_PROCESSING,
                        eventType = payload.eventType.name,
                        role = payload.recipientRole.name,
                        correlationFingerprint = payloadFp,
                        reason = "SESSION_GENERATION_OR_BINDING_CHANGED"
                    )
                )
                return PublishOutcome.SUPPRESSED_SESSION_CHANGED
            }

            return try {
                sink.publish(payload)
                diagnosticSink.record(
                    NotificationDiagnosticRecord(
                        event = NotificationDiagnosticEvent.NOTIFICATION_PUBLISHED,
                        eventType = payload.eventType.name,
                        role = payload.recipientRole.name,
                        correlationFingerprint = payloadFp
                    )
                )
                PublishOutcome.PUBLISHED
            } catch (e: Exception) {
                diagnosticSink.record(
                    NotificationDiagnosticRecord(
                        event = NotificationDiagnosticEvent.PUBLICATION_FAILED,
                        eventType = payload.eventType.name,
                        role = payload.recipientRole.name,
                        correlationFingerprint = payloadFp,
                        reason = e::class.java.simpleName
                    )
                )
                PublishOutcome.SUPPRESSED_PERMISSION_DENIED
            }
        }
    }

    fun clearAccountNotifications() {
        synchronized(publishLock) {
            sink.clearAll()
        }
    }
}
