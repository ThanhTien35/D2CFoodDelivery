package com.example.d2cfooddelivery.network

import com.google.gson.JsonParser
import java.io.IOException
import retrofit2.HttpException

data class ParsedApiError(
    val httpStatus: Int?,
    val code: String?,
    val message: String,
    val isValidationError: Boolean = false
)

private val KNOWN_ERROR_CODE_MESSAGES = mapOf(
    "QUOTE_REQUIRED" to "Vui lòng lấy báo giá vận chuyển trước khi đặt hàng.",
    "QUOTE_NOT_FOUND" to "Không tìm thấy báo giá vận chuyển. Vui lòng báo giá lại.",
    "QUOTE_EXPIRED" to "Báo giá vận chuyển đã hết hạn. Vui lòng báo giá lại.",
    "QUOTE_ALREADY_USED" to "Báo giá vận chuyển đã được sử dụng. Vui lòng báo giá lại.",
    "QUOTE_MISMATCH" to "Thông tin đơn hàng không khớp với báo giá. Vui lòng báo giá lại.",
    "QUOTE_PRICE_CHANGED" to "Giá đơn hàng đã thay đổi. Vui lòng cập nhật báo giá trước khi đặt hàng.",
    "QUOTE_STORE_BUSY" to "Hệ thống báo giá đang bận. Vui lòng thử lại sau.",
    "LEGACY_ZONE_QUOTE_DISABLED" to "Chế độ giao hàng hiện tại không hỗ trợ báo giá theo khu vực.",
    "PROVIDER_CONFIGURATION_ERROR" to "Cấu hình đối tác vận chuyển chưa hợp lệ.",
    "INVALID_SHIPPING_INPUT" to "Thông tin địa chỉ hoặc giao hàng không hợp lệ.",
    "PROVIDER_TIMEOUT" to "Hết thời gian chờ báo giá từ đối tác vận chuyển.",
    "PROVIDER_UNAVAILABLE" to "Không thể kết nối đối tác vận chuyển. Vui lòng thử lại.",
    "PROVIDER_AUTH_ERROR" to "Lỗi xác thực với đối tác vận chuyển.",
    "INVALID_PROVIDER_RESPONSE" to "Phản hồi báo giá từ đối tác không hợp lệ.",
    "PROVIDER_API_ERROR" to "Đối tác vận chuyển từ chối yêu cầu báo giá.",
    "SHIPMENT_CREATION_IN_PROGRESS" to "Đơn hàng đang trong quá trình tạo vận đơn.",
    "SHIPPING_FEE_CHANGED" to "Phí vận chuyển hiện tại đã thay đổi so với hóa đơn đã chốt.",
    "RECONCILIATION_REQUIRED" to "Vận đơn trước đó chưa xác định hoặc cần đối soát; không được tự tạo lại.",
    "RECONCILIATION_CONFLICT" to "Phát hiện xung đột khi đối soát vận đơn với đối tác.",
    "INSUFFICIENT_CORROBORATING_METADATA" to "Chưa đủ dữ liệu xác thực vận đơn đối tác khi đối soát.",
    "ORDER_LOCKED_FOR_DELIVERY" to "Đơn hàng đang tạo vận đơn hoặc đã có vận đơn thực tế, không thể thay đổi trạng thái.",
    "CONCURRENT_STATUS_OR_DISPATCH_CONFLICT" to "Trạng thái đơn hàng đã thay đổi hoặc đang được xử lý tạo vận đơn.",
    "PRODUCTION_CREATE_ORDER_DISABLED" to "Chưa cho phép tạo vận đơn AhaMove Production.",
    "MOCK_ADVANCE_NOT_ALLOWED" to "Không được phép giả lập tiến trình cho vận đơn đối tác hoặc ngoài chế độ Mock.",
    "RECONCILIATION_NOT_APPLICABLE_IN_MOCK" to "Mock mode không hỗ trợ đối soát đối tác.",
    "ORDER_NOT_FOUND" to "Không tìm thấy đơn hàng.",
    "ORDER_NOT_READY" to "Chỉ gọi tài xế khi đơn đã READY.",
    "ORDER_NO_LONGER_READY" to "Trạng thái đơn hàng đã thay đổi, không thể tạo vận đơn.",
    "PROVIDER_ENVIRONMENT_MISMATCH" to "Đơn hàng không thuộc môi trường đối tác vận chuyển hiện tại.",
    "MISSING_SHIPPING_SNAPSHOT" to "Đơn hàng thiếu thông tin vận chuyển đã chốt.",
    "INVALID_DELIVERY_COORDS" to "Tọa độ giao hàng không hợp lệ.",
    "INVALID_PICKUP_COORDS" to "Tọa độ lấy hàng không hợp lệ.",
    "FINANCIAL_SNAPSHOT_MISMATCH" to "Tổng tiền đơn hàng không nhất quán.",
    "COD_SNAPSHOT_MISMATCH" to "Thông tin thu hộ COD không khớp chính sách.",
    "INVALID_PAYMENT_SNAPSHOT" to "Phương thức thanh toán đối tác không hợp lệ.",
    "INVALID_SNAPSHOT_INPUT" to "Dữ liệu tạo vận đơn không hợp lệ.",
    "PRECHECK_ESTIMATE_FAILED" to "Không thể kiểm tra lại phí vận chuyển trước khi tạo vận đơn.",
    "AMBIGUOUS_ESTIMATE_FEE" to "Phí báo giá lại không nhất quán.",
    "POST_CREATE_PERSIST_FAILED" to "Đã tạo vận đơn trên đối tác nhưng lưu dữ liệu nội bộ thất bại; cần đối soát.",
    "CREATE_ORDER_REJECTED" to "Đối tác vận chuyển từ chối tạo vận đơn.",
    "CREATE_ORDER_UNKNOWN_OUTCOME" to "Chưa xác định được kết quả tạo vận đơn; cần đối soát.",
    "DUPLICATE_OR_CONFLICT" to "Xung đột mã vận đơn với đối tác; cần đối soát.",
    "PROVIDER_CREATE_CONFLICT" to "Yêu cầu tạo vận đơn bị xung đột trên hệ thống đối tác.",
    "SYNC_NOT_APPLICABLE_IN_MOCK" to "Chế độ hiện tại không hỗ trợ đồng bộ đối tác.",
    "SYNC_NOT_APPLICABLE_FOR_MOCK" to "Không thể đồng bộ đối tác cho vận đơn nội bộ hoặc không rõ nguồn gốc.",
    "PRODUCTION_SYNC_DISABLED" to "Chưa cho phép đồng bộ AhaMove Production.",
    "MISSING_PROVIDER_ORDER_ID" to "Vận đơn thiếu mã vận đơn đối tác.",
    "PROVIDER_SYNC_FAILED" to "Đồng bộ trạng thái từ AhaMove thất bại.",
    "PROVIDER_IDENTITY_MISMATCH" to "Mã vận đơn đối tác trả về không khớp.",
    "STALE_PROVIDER_EVENT" to "Phản hồi đối tác cũ hơn trạng thái đã lưu.",
    "CONCURRENT_OR_STALE_SYNC" to "Vận đơn đã được cập nhật bởi yêu cầu đồng bộ khác.",
    "DEMO_REGISTRATION_DISABLED" to "Đăng ký thông báo đẩy chưa được bật trên máy chủ.",
    "UNAUTHORIZED_MERCHANT_PRINCIPAL" to "Định danh cửa hàng không hợp lệ cho thông báo đẩy.",
    "INVALID_CUSTOMER_PRINCIPAL" to "Định danh khách hàng không hợp lệ cho thông báo đẩy.",
    "STALE_DEVICE_BINDING" to "Phiên đăng ký thông báo đã cũ hoặc đã đăng xuất.",
    "DEVICE_BINDING_CONFLICT" to "Xung đột phiên đăng ký thiết bị thông báo.",
    "PROVIDER_RATE_LIMITED" to "Đối tác vận chuyển đang giới hạn tần suất yêu cầu.",
    "PAYMENT_CAPTURE_NOT_VERIFIED" to "Chưa xác minh giao dịch thanh toán trước để hoàn tiền.",
    "REFUND_ALREADY_EXISTS" to "Yêu cầu hoàn tiền đã tồn tại cho đơn hàng này.",
    "REFUND_NOT_FOUND" to "Không tìm thấy yêu cầu hoàn tiền cho đơn hàng.",
    "REFUND_PERMANENT_FAILURE" to "Hoàn tiền thất bại vĩnh viễn, không thể thử lại tự động.",
    "REFUND_RECONCILIATION_REQUIRED" to "Chưa xác định kết quả hoàn tiền, vui lòng thực hiện đối soát.",
    "REFUND_IN_PROGRESS" to "Yêu cầu hoàn tiền đang được xử lý, vui lòng chờ.",
    "REFUND_RETRY_BACKOFF" to "Vui lòng chờ thêm trước khi thử lại hoàn tiền.",
    "CONCURRENT_REFUND_CLAIM" to "Yêu cầu hoàn tiền đang được xử lý bởi thao tác khác.",
    "INCONSISTENT_PAYMENT_REFUND" to "Dữ liệu thanh toán và hoàn tiền không nhất quán."
)

private fun defaultHttpMessage(status: Int): String = when (status) {
    400, 409, 422 -> "Dữ liệu không hợp lệ hoặc thao tác không thể thực hiện."
    401 -> "Phiên đăng nhập không hợp lệ."
    403 -> "Bạn không có quyền thực hiện thao tác này."
    404 -> "Không tìm thấy dữ liệu yêu cầu."
    504 -> "Hết thời gian chờ phản hồi từ máy chủ."
    in 500..599 -> "Máy chủ gặp sự cố. Vui lòng thử lại."
    else -> "Yêu cầu thất bại (HTTP $status)."
}

fun parseApiError(error: Throwable): ParsedApiError = when (error) {
    is HttpException -> {
        val status = error.code()
        val raw = try {
            error.response()?.errorBody()?.string().orEmpty()
        } catch (_: Exception) {
            ""
        }
        parseHttpErrorBody(status, raw)
    }
    is IOException -> ParsedApiError(
        httpStatus = null,
        code = "NETWORK_ERROR",
        message = "Không kết nối được máy chủ. Hãy kiểm tra mạng và FastAPI."
    )
    else -> ParsedApiError(
        httpStatus = null,
        code = null,
        message = error.message?.takeIf { it.isNotBlank() } ?: "Đã xảy ra lỗi. Vui lòng thử lại."
    )
}

internal fun parseHttpErrorBody(status: Int, rawBody: String): ParsedApiError {
    if (rawBody.isBlank()) {
        return ParsedApiError(httpStatus = status, code = null, message = defaultHttpMessage(status))
    }
    try {
        val root = JsonParser.parseString(rawBody)
        if (!root.isJsonObject) {
            return ParsedApiError(httpStatus = status, code = null, message = defaultHttpMessage(status))
        }
        val detail = root.asJsonObject.get("detail")
            ?: return ParsedApiError(httpStatus = status, code = null, message = defaultHttpMessage(status))

        // A. Structured error: {"detail": {"code": "...", "message": "..."}}
        if (detail.isJsonObject) {
            val detailObj = detail.asJsonObject
            val codeEl = detailObj.get("code")
            val msgEl = detailObj.get("message")
            val code = if (codeEl != null && codeEl.isJsonPrimitive) codeEl.asString.trim().takeIf { it.isNotEmpty() } else null
            val rawMsg = if (msgEl != null && msgEl.isJsonPrimitive) msgEl.asString.trim().takeIf { it.isNotEmpty() } else null
            val resolvedMsg = rawMsg ?: (code?.let { KNOWN_ERROR_CODE_MESSAGES[it] }) ?: defaultHttpMessage(status)
            return ParsedApiError(httpStatus = status, code = code, message = resolvedMsg)
        }

        // B. String error: {"detail": "..."}
        if (detail.isJsonPrimitive && detail.asJsonPrimitive.isString) {
            val msg = detail.asString.trim().takeIf { it.isNotEmpty() } ?: defaultHttpMessage(status)
            return ParsedApiError(httpStatus = status, code = null, message = msg)
        }

        // C. FastAPI validation error array: {"detail": [{"loc": [...], "msg": "...", "type": "..."}]}
        if (detail.isJsonArray) {
            val arr = detail.asJsonArray
            val messages = mutableListOf<String>()
            for (el in arr) {
                if (el.isJsonObject) {
                    val obj = el.asJsonObject
                    val msgEl = obj.get("msg")
                    val msg = if (msgEl != null && msgEl.isJsonPrimitive) msgEl.asString.trim() else ""
                    if (msg.isNotEmpty()) {
                        val locEl = obj.get("loc")
                        val field = if (locEl != null && locEl.isJsonArray && locEl.asJsonArray.size() > 0) {
                            val last = locEl.asJsonArray.get(locEl.asJsonArray.size() - 1)
                            if (last.isJsonPrimitive) last.asString else null
                        } else null
                        messages.add(if (field != null && field != "body") "$field: $msg" else msg)
                    }
                }
            }
            val combined = messages.takeIf { it.isNotEmpty() }?.joinToString("; ") ?: defaultHttpMessage(status)
            return ParsedApiError(
                httpStatus = status,
                code = "VALIDATION_ERROR",
                message = combined,
                isValidationError = true
            )
        }
    } catch (_: Exception) {
        // Malformed JSON or unexpected shape -> safe generic message
    }
    return ParsedApiError(httpStatus = status, code = null, message = defaultHttpMessage(status))
}

/** Consistent user-facing messages for Retrofit failures. */
fun apiErrorMessage(error: Throwable): String = parseApiError(error).message
