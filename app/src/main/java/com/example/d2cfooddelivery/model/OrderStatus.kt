package com.example.d2cfooddelivery.model

enum class OrderStatus(
    val label: String
) {
    PENDING("Chờ xác nhận"),
    CONFIRMED("Đã xác nhận"),
    PREPARING("Đang chuẩn bị"),
    READY("Sẵn sàng giao"),
    SHIPMENT_CREATED("Đã tạo vận đơn"),
    SEARCHING_DRIVER("Đang tìm tài xế"),
    DRIVER_ASSIGNED("Tài xế đã nhận đơn"),
    AT_PICKUP("Tài xế đã đến điểm lấy hàng"),
    DELIVERING("Đang giao hàng"),
    RETURNING("Đang hoàn hàng"),
    RETURNED("Đã hoàn hàng"),
    DELIVERED("Đã giao hàng thành công"),
    COMPLETED_UNVERIFIED("Chưa xác nhận giao hàng thành công"),
    REJECTED("Đã từ chối"),
    REFUND_PENDING("Đang chờ hoàn tiền"),
    REFUNDED("Đã hoàn tiền (mô phỏng)"),
    FINDING_DRIVER("Đang tìm tài xế"),
    PICKED_UP("Đã lấy hàng"),
    CANCELLED("Vận đơn đã hủy"),
    PROVIDER_UNKNOWN("Trạng thái chưa xác định"),
    UNKNOWN("Trạng thái chưa xác định")
}

object OrderStatusRules {

    fun canTransition(
        from: OrderStatus,
        to: OrderStatus
    ): Boolean {
        return when (from) {
            OrderStatus.PENDING ->
                to == OrderStatus.PREPARING ||
                to == OrderStatus.CONFIRMED ||
                to == OrderStatus.REJECTED ||
                to == OrderStatus.REFUND_PENDING

            OrderStatus.CONFIRMED ->
                to == OrderStatus.PREPARING

            OrderStatus.PREPARING ->
                to == OrderStatus.READY

            OrderStatus.READY ->
                to == OrderStatus.DRIVER_ASSIGNED

            OrderStatus.DRIVER_ASSIGNED ->
                to == OrderStatus.AT_PICKUP

            OrderStatus.AT_PICKUP ->
                to == OrderStatus.DELIVERING

            OrderStatus.DELIVERING ->
                to == OrderStatus.DELIVERED

            OrderStatus.REFUND_PENDING ->
                to == OrderStatus.REFUNDED

            else -> false
        }
    }
}
