package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.network.StoreCustomHoursDto
import com.example.d2cfooddelivery.network.StoreHoursDto
import com.example.d2cfooddelivery.network.StoreStatusDto
import com.example.d2cfooddelivery.network.StoreWriteDto
import com.google.gson.Gson
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class StoreCustomScheduleContractTest {

    private val gson = Gson()

    @Test
    fun a01_customScheduleJsonDeserializesCorrectly() {
        val json = """
            {
              "status": "OPEN",
              "weekly_hours": {"0": {"open": "08:00", "close": "22:00"}},
              "closed_dates": ["2026-12-25"],
              "custom_hours": {"2026-12-31": {"open": "10:00", "close": "20:00"}},
              "is_accepting_orders": true,
              "reason": "Đang nhận đơn",
              "timezone": "Asia/Ho_Chi_Minh",
              "local_time": "2026-11-28T09:00:00+07:00"
            }
        """.trimIndent()
        val dto = gson.fromJson(json, StoreStatusDto::class.java)
        val custom = dto.safeCustomHours()
        assertEquals(1, custom.size)
        assertEquals("10:00", custom["2026-12-31"]?.open)
        assertEquals("20:00", custom["2026-12-31"]?.close)
        assertEquals(listOf("2026-12-25"), dto.closed_dates)
    }

    @Test
    fun a02_olderResponseWithoutCustomHoursRemainsCompatible() {
        val legacyJson = """
            {
              "status": "CLOSED",
              "weekly_hours": {"0": {"open": "08:00", "close": "22:00"}},
              "closed_dates": [],
              "is_accepting_orders": false,
              "reason": "Cửa hàng đang đóng cửa",
              "timezone": "Asia/Ho_Chi_Minh",
              "local_time": "2026-11-28T09:00:00+07:00"
            }
        """.trimIndent()
        val dto = gson.fromJson(legacyJson, StoreStatusDto::class.java)
        assertNull(dto.custom_hours)
        assertTrue(dto.safeCustomHours().isEmpty())
        assertEquals("CLOSED", dto.status)
    }

    @Test
    fun a03_a05_requestSerializationUsesAuthoritativeFieldNamesAndPreservesWeekly() {
        val req = StoreCustomHoursDto(date = "2027-01-03", open = "09:00", close = "18:00")
        val json = gson.toJson(req)
        assertTrue(json.contains("\"date\":\"2027-01-03\""))
        assertTrue(json.contains("\"open\":\"09:00\""))
        assertTrue(json.contains("\"close\":\"18:00\""))

        val writeDto = StoreWriteDto(
            status = "OPEN",
            weekly_hours = mapOf("0" to StoreHoursDto("08:00", "22:00")),
            custom_hours = mapOf("2027-01-03" to StoreHoursDto("09:00", "18:00"))
        )
        val writeJson = gson.toJson(writeDto)
        assertTrue(writeJson.contains("\"weekly_hours\""))
        assertTrue(writeJson.contains("\"custom_hours\""))
    }
}
