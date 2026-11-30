package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.network.apiErrorMessage
import com.example.d2cfooddelivery.network.parseApiError
import com.example.d2cfooddelivery.network.parseHttpErrorBody
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.ResponseBody.Companion.toResponseBody
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.HttpException
import retrofit2.Response

class ApiErrorFormatterTest {

    @Test
    fun parsesStructuredQuotePriceChangedWithVietnameseUnicode() {
        val body = """{"detail":{"code":"QUOTE_PRICE_CHANGED","message":"Giá đơn hàng đã thay đổi. Vui lòng cập nhật báo giá trước khi đặt hàng."}}"""
        val parsed = parseHttpErrorBody(409, body)
        assertEquals(409, parsed.httpStatus)
        assertEquals("QUOTE_PRICE_CHANGED", parsed.code)
        assertEquals("Giá đơn hàng đã thay đổi. Vui lòng cập nhật báo giá trước khi đặt hàng.", parsed.message)
        assertFalse(parsed.isValidationError)
    }

    @Test
    fun parsesStructuredQuoteExpiredAndProviderTimeout() {
        val expired = parseHttpErrorBody(409, """{"detail":{"code":"QUOTE_EXPIRED","message":"Báo giá vận chuyển đã hết hạn"}}""")
        assertEquals("QUOTE_EXPIRED", expired.code)
        assertEquals("Báo giá vận chuyển đã hết hạn", expired.message)

        val timeout = parseHttpErrorBody(504, """{"detail":{"code":"PROVIDER_TIMEOUT","message":"Hết thời gian chờ báo giá"}}""")
        assertEquals(504, timeout.httpStatus)
        assertEquals("PROVIDER_TIMEOUT", timeout.code)
        assertEquals("Hết thời gian chờ báo giá", timeout.message)
    }

    @Test
    fun parsesStringDetail() {
        val parsed = parseHttpErrorBody(422, """{"detail":"Voucher đã hết hạn"}""")
        assertEquals(422, parsed.httpStatus)
        assertNull(parsed.code)
        assertEquals("Voucher đã hết hạn", parsed.message)
    }

    @Test
    fun parsesFastApiValidationArray() {
        val body = """{"detail":[{"loc":["body","phone"],"msg":"String should match pattern","type":"string_pattern_mismatch"}]}"""
        val parsed = parseHttpErrorBody(422, body)
        assertEquals(422, parsed.httpStatus)
        assertEquals("VALIDATION_ERROR", parsed.code)
        assertTrue(parsed.isValidationError)
        assertEquals("phone: String should match pattern", parsed.message)
    }

    @Test
    fun handlesMalformedJsonAndEmptyBodySafely() {
        val malformed = parseHttpErrorBody(502, "{not-valid-json")
        assertEquals(502, malformed.httpStatus)
        assertNull(malformed.code)
        assertFalse(malformed.message.contains("not-valid-json"))
        assertEquals("Máy chủ gặp sự cố. Vui lòng thử lại.", malformed.message)

        val empty = parseHttpErrorBody(404, "")
        assertEquals(404, empty.httpStatus)
        assertEquals("Không tìm thấy dữ liệu yêu cầu.", empty.message)
    }

    @Test
    fun apiErrorMessageFormatsHttpExceptionAndUnknownError() {
        val resp = Response.error<Any>(
            409,
            """{"detail":{"code":"QUOTE_EXPIRED","message":"Báo giá hết hạn"}}"""
                .toResponseBody("application/json".toMediaType())
        )
        val msg = apiErrorMessage(HttpException(resp))
        assertEquals("Báo giá hết hạn", msg)

        val unknown = parseApiError(IllegalStateException("Boom"))
        assertNull(unknown.httpStatus)
        assertEquals("Boom", unknown.message)
    }
}
