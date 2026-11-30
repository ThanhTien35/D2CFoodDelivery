package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.network.validateCustomScheduleInput
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

class StoreCustomScheduleStateTest {

    @Test
    fun a04_invalidDateAndTimeInputsAreRejected() {
        assertNotNull(validateCustomScheduleInput("2026-02-30", "09:00", "18:00"))
        assertNotNull(validateCustomScheduleInput("2026-13-01", "09:00", "18:00"))
        assertNotNull(validateCustomScheduleInput("31-12-2026", "09:00", "18:00"))
        assertNotNull(validateCustomScheduleInput("2026-12-31", "25:00", "18:00"))
        assertNotNull(validateCustomScheduleInput("2026-12-31", "20:00", "10:00"))
        assertNotNull(validateCustomScheduleInput("2026-12-31", "10:00", "10:00"))
    }

    @Test
    fun a06_validCustomDateAndLeapYearDateAreAccepted() {
        assertNull(validateCustomScheduleInput("2026-12-31", "10:00", "20:00"))
        assertNull(validateCustomScheduleInput("2024-02-29", "09:00", "18:00"))
        assertNotNull(validateCustomScheduleInput("2025-02-29", "09:00", "18:00"))
    }
}
