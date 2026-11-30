package com.example.d2cfooddelivery.model

enum class PaymentStatus {
    UNPAID,
    PAID_SIMULATED,
    REFUND_PENDING,
    REFUNDED_SIMULATED,
    REFUND_FAILED,
    LEGACY_UNVERIFIED,
    UNKNOWN;

    companion object {
        fun fromWire(raw: String?): PaymentStatus {
            val normalized = raw?.trim()?.uppercase() ?: return UNKNOWN
            return when (normalized) {
                "UNPAID" -> UNPAID
                "PAID_SIMULATED" -> PAID_SIMULATED
                "REFUND_PENDING" -> REFUND_PENDING
                "REFUNDED_SIMULATED" -> REFUNDED_SIMULATED
                "REFUND_FAILED" -> REFUND_FAILED
                "LEGACY_UNVERIFIED" -> LEGACY_UNVERIFIED
                else -> UNKNOWN
            }
        }
    }
}

enum class RefundStatus {
    NONE,
    PENDING,
    PROCESSING,
    SUCCEEDED,
    RETRYABLE_FAILURE,
    PERMANENT_FAILURE,
    UNKNOWN_OUTCOME,
    UNKNOWN;

    companion object {
        fun fromWire(raw: String?): RefundStatus {
            val normalized = raw?.trim()?.uppercase() ?: return NONE
            return when (normalized) {
                "PENDING" -> PENDING
                "PROCESSING" -> PROCESSING
                "SUCCEEDED" -> SUCCEEDED
                "RETRYABLE_FAILURE" -> RETRYABLE_FAILURE
                "PERMANENT_FAILURE" -> PERMANENT_FAILURE
                "UNKNOWN_OUTCOME" -> UNKNOWN_OUTCOME
                else -> UNKNOWN
            }
        }
    }
}

data class OrderPaymentSummary(
    val paymentMethod: String,
    val paymentStatus: PaymentStatus,
    val rawPaymentStatus: String? = null,
    val paidAmount: Int? = null,
    val refundStatus: RefundStatus = RefundStatus.NONE,
    val rawRefundStatus: String? = null,
    val refundAmount: Int? = null,
    val refundedAmount: Int? = null,
    val paymentIsSimulated: Boolean = true,
    val refundErrorCode: String? = null,
    val refundCompletedAt: String? = null,
    val refundActionAllowed: Boolean = false,
    val hasPaymentContractFields: Boolean = false
) {
    val isPrepaid: Boolean
        get() = paymentMethod.equals("MOCK_PREPAID", ignoreCase = true)

    val isCod: Boolean
        get() = paymentMethod.equals("COD", ignoreCase = true)

    val canRetryRefund: Boolean
        get() = refundActionAllowed &&
            (refundStatus == RefundStatus.PENDING || refundStatus == RefundStatus.RETRYABLE_FAILURE)

    val needsReconciliation: Boolean
        get() = refundStatus == RefundStatus.UNKNOWN_OUTCOME

    val isInProgress: Boolean
        get() = refundStatus == RefundStatus.PROCESSING

    val isPermanentFailure: Boolean
        get() = refundStatus == RefundStatus.PERMANENT_FAILURE

    val isLegacyUnverified: Boolean
        get() = paymentStatus == PaymentStatus.LEGACY_UNVERIFIED

    val isRefundSucceeded: Boolean
        get() = refundStatus == RefundStatus.SUCCEEDED ||
            paymentStatus == PaymentStatus.REFUNDED_SIMULATED

    val paymentMethodLabel: String
        get() = when {
            isPrepaid -> "Trả trước (mô phỏng - không giao dịch thật)"
            isCod -> "Thanh toán khi nhận (COD)"
            else -> paymentMethod
        }

    val paymentStatusDisplayLabel: String
        get() = when (paymentStatus) {
            PaymentStatus.UNPAID -> "Chưa thanh toán (COD)"
            PaymentStatus.PAID_SIMULATED -> "Đã thanh toán (mô phỏng)"
            PaymentStatus.REFUND_PENDING -> "Đang chờ hoàn tiền (mô phỏng)"
            PaymentStatus.REFUNDED_SIMULATED -> "Đã hoàn tiền (mô phỏng)"
            PaymentStatus.REFUND_FAILED -> "Hoàn tiền thất bại (mô phỏng)"
            PaymentStatus.LEGACY_UNVERIFIED -> "Đơn trả trước cũ (chưa xác minh giao dịch)"
            PaymentStatus.UNKNOWN -> "Trạng thái thanh toán không xác định"
        }

    val refundStatusDisplayLabel: String?
        get() = when (refundStatus) {
            RefundStatus.NONE -> null
            RefundStatus.PENDING -> "Đang chờ hoàn tiền (mô phỏng)"
            RefundStatus.PROCESSING -> "Đang xử lý hoàn tiền (mô phỏng)"
            RefundStatus.SUCCEEDED -> "Đã hoàn tiền (mô phỏng)"
            RefundStatus.RETRYABLE_FAILURE -> "Hoàn tiền thất bại — có thể thử lại (mô phỏng)"
            RefundStatus.PERMANENT_FAILURE -> "Hoàn tiền thất bại vĩnh viễn — cần hỗ trợ thủ công"
            RefundStatus.UNKNOWN_OUTCOME -> "Chưa xác định kết quả hoàn tiền — cần đối soát"
            RefundStatus.UNKNOWN -> "Trạng thái hoàn tiền không xác định"
        }
}
