package com.example.d2cfooddelivery.notification

import android.content.Context
import com.example.d2cfooddelivery.BuildConfig
import com.example.d2cfooddelivery.data.NotificationRepository
import com.example.d2cfooddelivery.network.RetrofitClient
import com.google.firebase.messaging.FirebaseMessaging

/**
 * Explicit alert ownership policy (Section 18):
 * Prevents duplicate audible/system alerts when FCM is enabled & active,
 * while preserving legacy local alerts when FCM is disabled or registration is unavailable.
 */
object NotificationAlertPolicy {
    fun shouldUseLegacyMerchantBell(
        fcmEnabled: Boolean,
        registrationState: RegistrationState
    ): Boolean = !(fcmEnabled && registrationState == RegistrationState.ACTIVE)

    fun shouldUseLegacyTrackingAlert(
        fcmEnabled: Boolean,
        registrationState: RegistrationState
    ): Boolean = !(fcmEnabled && registrationState == RegistrationState.ACTIVE)
}

object NotificationRuntime {
    @Volatile
    private var initialized = false
    private lateinit var sessionStoreInstance: NotificationSessionStore
    private lateinit var dedupStoreInstance: NotificationDedupStore
    private lateinit var diagnosticSinkInstance: NotificationDiagnosticSink
    private lateinit var publisherInstance: NotificationPublisher
    private lateinit var coordinatorInstance: NotificationRegistrationCoordinator

    fun isFcmRegistrationEnabled(): Boolean = BuildConfig.FCM_REGISTRATION_ENABLED

    fun ensureInitialized(context: Context) {
        if (initialized) return
        synchronized(this) {
            if (initialized) return
            val appCtx = context.applicationContext
            NotificationChannels.ensureChannels(appCtx)
            if (isFcmRegistrationEnabled()) {
                runCatching { FirebaseMessaging.getInstance().isAutoInitEnabled = true }
            }
            sessionStoreInstance = NotificationSessionStore.create(appCtx)
            dedupStoreInstance = NotificationDedupStore.create(appCtx)
            diagnosticSinkInstance = LogcatNotificationDiagnosticSink()
            val sink = AndroidNotificationSystemSink(appCtx)
            publisherInstance = NotificationPublisher(
                sessionStore = sessionStoreInstance,
                dedupStore = dedupStoreInstance,
                sink = sink,
                diagnosticSink = diagnosticSinkInstance
            )
            coordinatorInstance = NotificationRegistrationCoordinator(
                sessionStore = sessionStoreInstance,
                repository = NotificationRepository(RetrofitClient.notificationApi),
                tokenSource = if (isFcmRegistrationEnabled()) {
                    FirebaseFcmTokenSource(::isFcmRegistrationEnabled)
                } else {
                    DisabledFcmTokenSource()
                },
                fcmRegistrationEnabled = ::isFcmRegistrationEnabled,
                onClearDisplayedNotifications = { publisherInstance.clearAccountNotifications() }
            )
            initialized = true
        }
    }

    fun sessionStore(context: Context): NotificationSessionStore {
        ensureInitialized(context)
        return sessionStoreInstance
    }

    fun publisher(context: Context): NotificationPublisher {
        ensureInitialized(context)
        return publisherInstance
    }

    fun coordinator(context: Context): NotificationRegistrationCoordinator {
        ensureInitialized(context)
        return coordinatorInstance
    }

    fun diagnosticSink(context: Context): NotificationDiagnosticSink {
        ensureInitialized(context)
        return diagnosticSinkInstance
    }
}
