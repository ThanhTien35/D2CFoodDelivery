package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.notification.NotificationAlertPolicy
import com.example.d2cfooddelivery.notification.RegistrationState
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class NotificationAlertPolicyTest {

    @Test
    fun `N07 N08 legacy local alert suppressed only when FCM is enabled and active`() {
        // Case A: FCM disabled -> legacy alerts preserved
        assertTrue(NotificationAlertPolicy.shouldUseLegacyMerchantBell(false, RegistrationState.INACTIVE))
        assertTrue(NotificationAlertPolicy.shouldUseLegacyTrackingAlert(false, RegistrationState.ACTIVE))

        // Case B: FCM enabled and ACTIVE -> suppress legacy alerts to avoid duplicates
        assertFalse(NotificationAlertPolicy.shouldUseLegacyMerchantBell(true, RegistrationState.ACTIVE))
        assertFalse(NotificationAlertPolicy.shouldUseLegacyTrackingAlert(true, RegistrationState.ACTIVE))

        // Case C: FCM enabled but registration PENDING or UNAVAILABLE -> preserve legacy local alert
        assertTrue(NotificationAlertPolicy.shouldUseLegacyMerchantBell(true, RegistrationState.PENDING))
        assertTrue(NotificationAlertPolicy.shouldUseLegacyMerchantBell(true, RegistrationState.UNAVAILABLE))
        assertTrue(NotificationAlertPolicy.shouldUseLegacyTrackingAlert(true, RegistrationState.UNAVAILABLE))
    }
}
