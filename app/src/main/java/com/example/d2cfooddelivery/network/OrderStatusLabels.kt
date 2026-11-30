package com.example.d2cfooddelivery.network

/** Maps backend statuses to Vietnamese labels without changing existing enum types. */
fun orderStatusLabel(status: String): String = when (status.uppercase()) {
    "PENDING" -> "Chờ xác nhận"
    "CONFIRMED" -> "Đã xác nhận"
    "PREPARING" -> "Đang chuẩn bị"
    "READY" -> "Đã chuẩn bị xong"
    "DRIVER_ASSIGNED" -> "Đã phân công tài xế"
    "AT_PICKUP" -> "Tài xế đã đến cửa hàng"
    "DELIVERING" -> "Đang giao hàng"
    "DELIVERED" -> "Đã giao thành công"
    "REJECTED" -> "Đã từ chối"
    "REFUND_PENDING" -> "Đang chờ hoàn tiền"
    "REFUNDED" -> "Đã hoàn tiền (mô phỏng)"
    else -> "Trạng thái: $status"
}
