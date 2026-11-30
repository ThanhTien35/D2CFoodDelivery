package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.notification.InMemorySessionStorage
import com.example.d2cfooddelivery.notification.NotificationRole
import com.example.d2cfooddelivery.notification.NotificationSessionStore
import com.example.d2cfooddelivery.notification.RegistrationState
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationSessionStoreTest {

    @Test
    fun `S01 S02 S03 S04 S13 S14 persistent installation id and session lifecycle`() {
        val storage = InMemorySessionStorage()
        var gen = 0
        val store = NotificationSessionStore(storage) { "uuid-${++gen}" }
        val installId = store.snapshot().installationId
        assertEquals("uuid-1", installId)

        // S13: Persistent recovery with same storage keeps installationId
        val storeRestarted = NotificationSessionStore(storage) { "uuid-${++gen}" }
        assertEquals(installId, storeRestarted.snapshot().installationId)

        // S02: Customer login
        val sCust = store.beginSession("customer-demo", NotificationRole.CUSTOMER)
        assertTrue(sCust.isLoggedIn)
        assertEquals("customer-demo", sCust.principalId)
        assertEquals(NotificationRole.CUSTOMER, sCust.principalRole)
        assertEquals(1, sCust.bindingVersion)

        // S14: Startup without active app login clears leftover notification session
        storeRestarted.suppressInactiveAppSessionOnStartup(isAppSessionLoggedIn = false)
        val afterRestartLoggedOut = storeRestarted.snapshot()
        assertFalse(afterRestartLoggedOut.isLoggedIn)
        assertNull(afterRestartLoggedOut.principalId)
        assertEquals(RegistrationState.INACTIVE, afterRestartLoggedOut.registrationState)

        // S03 & S04: Merchant login then logout invalidates immediately and records pending unregister
        val sMerch = store.beginSession("merchant-demo", NotificationRole.MERCHANT)
        assertEquals(2, sMerch.bindingVersion)
        val (loggedOut, unregTarget) = store.invalidateSessionForLogout()
        assertFalse(loggedOut.isLoggedIn)
        assertEquals(installId to 2, unregTarget)
    }
}
