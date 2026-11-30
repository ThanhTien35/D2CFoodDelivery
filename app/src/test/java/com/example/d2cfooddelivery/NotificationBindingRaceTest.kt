package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.NotificationRepository
import com.example.d2cfooddelivery.network.DeviceRegisterRequest
import com.example.d2cfooddelivery.network.DeviceRegisterResponse
import com.example.d2cfooddelivery.network.DeviceUnregisterRequest
import com.example.d2cfooddelivery.network.DeviceUnregisterResponse
import com.example.d2cfooddelivery.network.NotificationApi
import com.example.d2cfooddelivery.notification.FcmRegistrationTokenSource
import com.example.d2cfooddelivery.notification.InMemoryDedupStorage
import com.example.d2cfooddelivery.notification.InMemorySessionStorage
import com.example.d2cfooddelivery.notification.NotificationChannels
import com.example.d2cfooddelivery.notification.NotificationDedupStore
import com.example.d2cfooddelivery.notification.NotificationPayload
import com.example.d2cfooddelivery.notification.NotificationPublisher
import com.example.d2cfooddelivery.notification.NotificationRegistrationCoordinator
import com.example.d2cfooddelivery.notification.NotificationRole
import com.example.d2cfooddelivery.notification.NotificationSessionStore
import com.example.d2cfooddelivery.notification.NotificationSystemSink
import com.example.d2cfooddelivery.notification.PublishOutcome
import com.example.d2cfooddelivery.notification.RegistrationState
import kotlinx.coroutines.runBlocking
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.HttpException
import retrofit2.Response

class NotificationBindingRaceTest {

    private fun payloadMap(
        nid: String = "nid-1",
        installId: String = "inst-race-1",
        bindingVer: Int = 1,
        role: String = "CUSTOMER",
        recipientId: String = "customer-demo",
        schema: String = "2"
    ): Map<String, String> = mapOf(
        "schema_version" to schema,
        "notification_id" to nid,
        "event_id" to "ev-$nid",
        "event_type" to "ORDER_ACCEPTED",
        "order_id" to "1",
        "recipient_role" to role,
        "intended_recipient_id" to recipientId,
        "installation_id" to installId,
        "binding_version" to bindingVer.toString(),
        "channel_id" to NotificationChannels.CHANNEL_CUSTOMER_UPDATES,
        "title" to "T",
        "body" to "B"
    )

    @Test
    fun `A05 A06 A07 token rotation increments version and HTTP 409 does not retry-escalate`() = runBlocking {
        val store = NotificationSessionStore(InMemorySessionStorage()) { "inst-race-1" }
        val requests = mutableListOf<DeviceRegisterRequest>()
        var throw409 = false

        val api = object : NotificationApi {
            override suspend fun registerDevice(request: DeviceRegisterRequest): DeviceRegisterResponse {
                requests.add(request)
                if (throw409) {
                    val body = """{"detail":{"code":"STALE_DEVICE_BINDING"}}"""
                        .toResponseBody("application/json".toMediaType())
                    throw HttpException(Response.error<Any>(409, body))
                }
                return DeviceRegisterResponse(1, request.installationId, request.principalRole, request.bindingVersion, true, "2026-11-26T12:00:00")
            }

            override suspend fun unregisterDevice(request: DeviceUnregisterRequest) =
                DeviceUnregisterResponse(request.installationId, 1, false, "2026-11-26T12:00:00")
        }

        val coord = NotificationRegistrationCoordinator(
            sessionStore = store,
            repository = NotificationRepository(api),
            tokenSource = object : FcmRegistrationTokenSource {
                override suspend fun fetchToken() = Result.success("tok-v1-synthetic")
            },
            fcmRegistrationEnabled = { true }
        )

        coord.onLoginSuccess("customer-demo", NotificationRole.CUSTOMER)
        assertEquals(1, requests.last().bindingVersion)
        assertEquals(RegistrationState.ACTIVE, coord.status.value.registrationState)

        // A05: Token rotation uses bindingVersion=2
        coord.onNewToken("tok-v2-synthetic")
        assertEquals(2, requests.last().bindingVersion)
        assertEquals(RegistrationState.ACTIVE, coord.status.value.registrationState)

        // A06 & A07: HTTP 409 sets UNAVAILABLE without uncontrolled retry escalation
        throw409 = true
        val countBefore = requests.size
        coord.onNewToken("tok-v3-synthetic")
        assertEquals(countBefore + 1, requests.size)
        assertEquals(RegistrationState.UNAVAILABLE, coord.status.value.registrationState)
        assertTrue(coord.status.value.lastErrorMessage?.contains("cũ") == true)
    }

    @Test
    fun `A08 A09 A10 A11 A12 A13 binding validation same-principal re-login and logout cleanup`() {
        val store = NotificationSessionStore(InMemorySessionStorage()) { "inst-race-1" }
        val dedup = NotificationDedupStore(InMemoryDedupStorage())
        val published = mutableListOf<NotificationPayload>()
        var cleared = 0
        val sink = object : NotificationSystemSink {
            override fun canPostNotifications(): Boolean = true
            override fun publish(payload: NotificationPayload) { published.add(payload) }
            override fun clearAll() {
                cleared++
                published.clear()
            }
        }
        val pub = NotificationPublisher(store, dedup, sink)

        // A10: Same-principal login (v1) -> logout -> re-login (v2)
        store.beginSession("customer-demo", NotificationRole.CUSTOMER)
        store.invalidateSessionForLogout()
        store.beginSession("customer-demo", NotificationRole.CUSTOMER)

        // A09 & A10: Delayed message from v1 suppressed
        assertEquals(
            PublishOutcome.SUPPRESSED_RECIPIENT_MISMATCH,
            pub.processIncomingData(payloadMap(nid = "n-old", bindingVer = 1))
        )

        // A08: Wrong installation_id suppressed
        assertEquals(
            PublishOutcome.SUPPRESSED_RECIPIENT_MISMATCH,
            pub.processIncomingData(payloadMap(nid = "n-other-inst", installId = "inst-other", bindingVer = 2))
        )

        // A12: Missing binding_version or legacy schema_version=1 rejected
        assertEquals(
            PublishOutcome.SUPPRESSED_INVALID_PAYLOAD,
            pub.processIncomingData(payloadMap(nid = "n-legacy", schema = "1"))
        )

        // A11: Current binding v2 accepted
        assertEquals(
            PublishOutcome.PUBLISHED,
            pub.processIncomingData(payloadMap(nid = "n-cur", bindingVer = 2))
        )
        assertEquals(1, published.size)

        // A13: Logout clears displayed notifications and suppresses subsequent messages
        store.invalidateSessionForLogout()
        pub.clearAccountNotifications()
        assertEquals(0, published.size)
        assertEquals(1, cleared)
        assertEquals(
            PublishOutcome.SUPPRESSED_UNAUTHENTICATED,
            pub.processIncomingData(payloadMap(nid = "n-after-logout", bindingVer = 2))
        )
    }
}
