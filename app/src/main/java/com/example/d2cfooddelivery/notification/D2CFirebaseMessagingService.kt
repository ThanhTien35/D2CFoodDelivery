package com.example.d2cfooddelivery.notification

import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

class D2CFirebaseMessagingService : FirebaseMessagingService() {

    private val serviceScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    override fun onNewToken(token: String) {
        super.onNewToken(token)
        if (!NotificationRuntime.isFcmRegistrationEnabled()) return
        val coordinator = NotificationRuntime.coordinator(applicationContext)
        serviceScope.launch {
            coordinator.onNewToken(token)
        }
    }

    override fun onMessageReceived(message: RemoteMessage) {
        super.onMessageReceived(message)
        NotificationRuntime.diagnosticSink(applicationContext).record(
            NotificationDiagnosticRecord(
                event = NotificationDiagnosticEvent.FCM_MESSAGE_RECEIVED,
                correlationFingerprint = NotificationDiagnostics.fingerprint(message.messageId),
                reason = if (message.data.isEmpty()) "EMPTY_DATA" else null
            )
        )
        if (message.data.isEmpty()) return
        val publisher = NotificationRuntime.publisher(applicationContext)
        publisher.processIncomingData(message.data)
    }
}
