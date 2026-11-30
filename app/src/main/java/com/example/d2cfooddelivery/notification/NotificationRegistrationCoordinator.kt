package com.example.d2cfooddelivery.notification

import com.example.d2cfooddelivery.data.NotificationRepository
import com.example.d2cfooddelivery.network.parseApiError
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class NotificationRegistrationStatus(
    val registrationState: RegistrationState = RegistrationState.INACTIVE,
    val lastErrorMessage: String? = null
)

class NotificationRegistrationCoordinator(
    private val sessionStore: NotificationSessionStore,
    private val repository: NotificationRepository,
    private val tokenSource: FcmRegistrationTokenSource,
    private val fcmRegistrationEnabled: () -> Boolean,
    private val onClearDisplayedNotifications: () -> Unit = {},
    private val scope: CoroutineScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
) {
    private var activeRegisterJob: Job? = null
    private val _status = MutableStateFlow(NotificationRegistrationStatus())
    val status: StateFlow<NotificationRegistrationStatus> = _status.asStateFlow()

    suspend fun onLoginSuccess(principalId: String, role: NotificationRole) {
        activeRegisterJob?.cancel()
        val snap = sessionStore.beginSession(principalId, role)
        _status.value = NotificationRegistrationStatus(
            registrationState = snap.registrationState,
            lastErrorMessage = null
        )

        if (!fcmRegistrationEnabled()) {
            sessionStore.markRegistrationUnavailable(snap.sessionGeneration)
            _status.value = NotificationRegistrationStatus(
                registrationState = RegistrationState.UNAVAILABLE,
                lastErrorMessage = "FCM registration disabled"
            )
            return
        }

        val tokenResult = tokenSource.fetchToken()
        val token = tokenResult.getOrElse {
            if (sessionStore.markRegistrationUnavailable(snap.sessionGeneration)) {
                _status.value = NotificationRegistrationStatus(
                    registrationState = RegistrationState.UNAVAILABLE,
                    lastErrorMessage = "Không thể lấy token thông báo"
                )
            }
            return
        }

        registerForSnapshot(snap, token)
    }

    suspend fun onNewToken(rawToken: String) {
        val clean = rawToken.trim()
        if (clean.isEmpty()) return
        sessionStore.setCachedToken(clean)

        if (!fcmRegistrationEnabled()) {
            return
        }
        val snap = sessionStore.allocateNextBindingVersionForRotation() ?: return
        _status.value = NotificationRegistrationStatus(
            registrationState = snap.registrationState,
            lastErrorMessage = null
        )
        registerForSnapshot(snap, clean)
    }

    fun launchLogout(): Job {
        activeRegisterJob?.cancel()
        val (_, unregisterTarget) = sessionStore.invalidateSessionForLogout()
        _status.value = NotificationRegistrationStatus(RegistrationState.INACTIVE, null)
        onClearDisplayedNotifications()

        return scope.launch {
            if (unregisterTarget != null) {
                val (installId, bindingVer) = unregisterTarget
                repository.unregisterDevice(installId, bindingVer)
                    .onSuccess {
                        sessionStore.clearPendingUnregister(installId, bindingVer)
                    }
            }
        }
    }

    private suspend fun registerForSnapshot(snap: NotificationSessionSnapshot, token: String) {
        val pid = snap.principalId ?: return
        val role = snap.principalRole ?: return

        val res = repository.registerDevice(
            installationId = snap.installationId,
            registrationToken = token,
            principalId = pid,
            principalRole = role.name,
            bindingVersion = snap.bindingVersion
        )
        res.onSuccess { body ->
            val current = sessionStore.snapshot()
            if (current.sessionGeneration != snap.sessionGeneration ||
                !current.matchesRecipient(role, pid) ||
                body.installationId != snap.installationId ||
                body.principalRole != role.name ||
                !body.active
            ) {
                return
            }
            if (sessionStore.markRegistrationActive(snap.sessionGeneration, body.bindingVersion)) {
                _status.value = NotificationRegistrationStatus(RegistrationState.ACTIVE, null)
            }
        }.onFailure { err ->
            val parsed = parseApiError(err)
            if (sessionStore.markRegistrationUnavailable(snap.sessionGeneration)) {
                _status.value = NotificationRegistrationStatus(
                    registrationState = RegistrationState.UNAVAILABLE,
                    lastErrorMessage = parsed.message
                )
            }
        }
    }
}
