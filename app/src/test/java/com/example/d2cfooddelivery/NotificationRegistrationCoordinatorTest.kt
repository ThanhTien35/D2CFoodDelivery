package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.NotificationRepository
import com.example.d2cfooddelivery.network.DeviceRegisterRequest
import com.example.d2cfooddelivery.network.DeviceRegisterResponse
import com.example.d2cfooddelivery.network.DeviceUnregisterRequest
import com.example.d2cfooddelivery.network.DeviceUnregisterResponse
import com.example.d2cfooddelivery.network.NotificationApi
import com.example.d2cfooddelivery.notification.FcmRegistrationTokenSource
import com.example.d2cfooddelivery.notification.InMemorySessionStorage
import com.example.d2cfooddelivery.notification.NotificationRegistrationCoordinator
import com.example.d2cfooddelivery.notification.NotificationRole
import com.example.d2cfooddelivery.notification.NotificationSessionStore
import com.example.d2cfooddelivery.notification.RegistrationState
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

private class FakeNotificationApi : NotificationApi {
    val registerCalls = mutableListOf<DeviceRegisterRequest>()
    val unregisterCalls = mutableListOf<DeviceUnregisterRequest>()
    var registerGate: CompletableDeferred<Unit>? = null
    var failRegister = false
    var failUnregister = false

    override suspend fun registerDevice(request: DeviceRegisterRequest): DeviceRegisterResponse {
        registerCalls.add(request)
        registerGate?.await()
        if (failRegister) error("Network error")
        return DeviceRegisterResponse(
            registrationId = registerCalls.size,
            installationId = request.installationId,
            principalRole = request.principalRole,
            bindingVersion = request.bindingVersion ?: 1,
            active = true,
            updatedAt = "2026-11-26T10:00:00"
        )
    }

    override suspend fun unregisterDevice(request: DeviceUnregisterRequest): DeviceUnregisterResponse {
        unregisterCalls.add(request)
        if (failUnregister) error("Network error")
        return DeviceUnregisterResponse(
            installationId = request.installationId,
            deactivatedCount = 1,
            active = false,
            updatedAt = "2026-11-26T10:00:00"
        )
    }
}

class NotificationRegistrationCoordinatorTest {

    @Test
    fun `S05 S06 S07 S08 S09 S10 S11 S12 login switch rotation logout and stale callback protection`() = runBlocking {
        val store = NotificationSessionStore(InMemorySessionStorage())
        val api = FakeNotificationApi()
        var tokenVal = "fcm_tok_v1_synthetic"
        val tokenSrc = object : FcmRegistrationTokenSource {
            override suspend fun fetchToken(): Result<String> = Result.success(tokenVal)
        }
        var clearedCount = 0
        val coord = NotificationRegistrationCoordinator(
            sessionStore = store,
            repository = NotificationRepository(api),
            tokenSource = tokenSrc,
            fcmRegistrationEnabled = { true },
            onClearDisplayedNotifications = { clearedCount++ }
        )

        // S05 & S07: Start Customer login, pause register in-flight, switch to Merchant -> old callback rejected
        val gate = CompletableDeferred<Unit>()
        api.registerGate = gate
        val custJob = launch { coord.onLoginSuccess("customer-demo", NotificationRole.CUSTOMER) }
        while (api.registerCalls.isEmpty()) kotlinx.coroutines.yield()

        api.registerGate = null
        coord.onLoginSuccess("merchant-demo", NotificationRole.MERCHANT)
        assertEquals(RegistrationState.ACTIVE, coord.status.value.registrationState)
        assertEquals(NotificationRole.MERCHANT, store.snapshot().principalRole)

        gate.complete(Unit)
        custJob.join()
        assertEquals(NotificationRole.MERCHANT, store.snapshot().principalRole)
        assertEquals(2, store.snapshot().bindingVersion)

        // S09: Token rotation with active Merchant session
        tokenVal = "fcm_tok_v2_rotated"
        coord.onNewToken(tokenVal)
        assertEquals("fcm_tok_v2_rotated", api.registerCalls.last().registrationToken)

        // S12: Failed unregister does not block logout and keeps pending unregister
        api.failUnregister = true
        val unregJob = coord.launchLogout()
        assertFalse(store.snapshot().isLoggedIn)
        assertEquals(1, clearedCount)
        unregJob.join()
        assertEquals(3, store.snapshot().pendingUnregisterBindingVersion)

        // S10: Token callback after logout does NOT call register
        val callsBefore = api.registerCalls.size
        coord.onNewToken("fcm_tok_v3_after_logout")
        assertEquals(callsBefore, api.registerCalls.size)

        // S11: Failed register does not report ACTIVE
        api.failRegister = true
        coord.onLoginSuccess("customer-demo", NotificationRole.CUSTOMER)
        assertEquals(RegistrationState.UNAVAILABLE, coord.status.value.registrationState)
        assertTrue(store.snapshot().bindingVersion >= 3)
    }
}
