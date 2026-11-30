package com.example.d2cfooddelivery.notification

import com.google.firebase.messaging.FirebaseMessaging
import kotlin.coroutines.resume
import kotlinx.coroutines.suspendCancellableCoroutine

interface FcmRegistrationTokenSource {
    suspend fun fetchToken(): Result<String>
}

class DisabledFcmTokenSource : FcmRegistrationTokenSource {
    override suspend fun fetchToken(): Result<String> =
        Result.failure(IllegalStateException("FCM_REGISTRATION_DISABLED"))
}

class FirebaseFcmTokenSource(
    private val isEnabled: () -> Boolean
) : FcmRegistrationTokenSource {
    override suspend fun fetchToken(): Result<String> {
        if (!isEnabled()) {
            return Result.failure(IllegalStateException("FCM_REGISTRATION_DISABLED"))
        }
        return suspendCancellableCoroutine { cont ->
            FirebaseMessaging.getInstance().token
                .addOnSuccessListener { token ->
                    if (cont.isActive) {
                        if (token.isNullOrBlank()) {
                            cont.resume(Result.failure(IllegalStateException("EMPTY_FCM_TOKEN")))
                        } else {
                            cont.resume(Result.success(token.trim()))
                        }
                    }
                }
                .addOnFailureListener { exc ->
                    if (cont.isActive) {
                        cont.resume(Result.failure(exc))
                    }
                }
        }
    }
}
