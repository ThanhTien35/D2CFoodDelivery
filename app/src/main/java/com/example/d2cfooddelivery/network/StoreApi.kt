package com.example.d2cfooddelivery.network

import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.POST
import retrofit2.http.PUT
import retrofit2.http.Path

// 0 = Monday, 6 = Sunday; null = closed on that day.
data class StoreHoursDto(val open: String, val close: String)
data class StoreWriteDto(
    val status: String,
    val weekly_hours: Map<String, StoreHoursDto?>,
    val busy_duration_minutes: Int? = null,
    val custom_hours: Map<String, StoreHoursDto>? = null
)
data class StoreClosureDto(val date: String)
data class StoreCustomHoursDto(val date: String, val open: String, val close: String)
data class StoreStatusDto(
    val status: String,
    val weekly_hours: Map<String, StoreHoursDto?>,
    val closed_dates: List<String>,
    val is_accepting_orders: Boolean,
    val reason: String,
    val timezone: String,
    val local_time: String,
    val busy_until: String? = null,
    val custom_hours: Map<String, StoreHoursDto>? = null
) {
    fun safeCustomHours(): Map<String, StoreHoursDto> = custom_hours ?: emptyMap()
}

private val ISO_DATE_REGEX = Regex("""^\d{4}-\d{2}-\d{2}$""")
private val HH_MM_REGEX = Regex("""^([01][0-9]|2[0-3]):[0-5][0-9]$""")

fun validateCustomScheduleInput(date: String, open: String, close: String): String? {
    val d = date.trim()
    val o = open.trim()
    val c = close.trim()
    if (!ISO_DATE_REGEX.matches(d)) {
        return "Ngày áp dụng phải đúng định dạng YYYY-MM-DD"
    }
    val parts = d.split("-")
    val year = parts[0].toIntOrNull() ?: return "Ngày áp dụng không hợp lệ"
    val month = parts[1].toIntOrNull() ?: return "Ngày áp dụng không hợp lệ"
    val day = parts[2].toIntOrNull() ?: return "Ngày áp dụng không hợp lệ"
    if (month !in 1..12) return "Ngày áp dụng không hợp lệ"
    val maxDay = when (month) {
        1, 3, 5, 7, 8, 10, 12 -> 31
        4, 6, 9, 11 -> 30
        2 -> if ((year % 4 == 0 && year % 100 != 0) || (year % 400 == 0)) 29 else 28
        else -> 0
    }
    if (day !in 1..maxDay) return "Ngày áp dụng không hợp lệ"
    if (!HH_MM_REGEX.matches(o) || !HH_MM_REGEX.matches(c)) {
        return "Giờ mở/đóng phải đúng định dạng HH:mm (00:00 - 23:59)"
    }
    if (o >= c) {
        return "Giờ đóng cửa phải sau giờ mở cửa"
    }
    return null
}

interface StoreApi {
    @GET("store/status") suspend fun getStatus(): StoreStatusDto
    @GET("merchant/store/settings") suspend fun getSettings(): StoreStatusDto
    @PUT("merchant/store/settings") suspend fun saveSettings(@Body body: StoreWriteDto): StoreStatusDto
    @POST("merchant/store/closures") suspend fun addClosure(@Body body: StoreClosureDto): StoreStatusDto
    @DELETE("merchant/store/closures/{date}") suspend fun removeClosure(@Path("date") date: String): StoreStatusDto
    @PUT("merchant/store/custom-hours") suspend fun upsertCustomHours(@Body body: StoreCustomHoursDto): StoreStatusDto
    @DELETE("merchant/store/custom-hours/{date}") suspend fun removeCustomHours(@Path("date") date: String): StoreStatusDto
}
