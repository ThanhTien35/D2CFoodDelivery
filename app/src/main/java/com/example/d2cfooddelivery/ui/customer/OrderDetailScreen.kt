package com.example.d2cfooddelivery.ui.customer

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.orderStatusLabel
import com.example.d2cfooddelivery.ui.common.FoodThumbnail

@Composable
fun OrderDetailScreen(
    order: DemoOrder?,
    onBack: () -> Unit,
    onTrackingClick: () -> Unit = {},
    onRatingClick: () -> Unit = {},
    onReorderClick: () -> Unit = {}
) {
    Scaffold(
        topBar = {
            Surface(
                color = MaterialTheme.colorScheme.primaryContainer
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(12.dp)
                ) {
                    TextButton(onClick = onBack) {
                        Text("← Quay lại")
                    }

                    Text(
                        text = "Chi tiết đơn hàng",
                        modifier = Modifier.padding(top = 12.dp),
                        fontSize = 20.sp,
                        fontWeight = FontWeight.Bold
                    )
                }
            }
        }
    ) { innerPadding ->

        if (order == null) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding)
            ) {
                Text(
                    text = "Không tìm thấy đơn hàng",
                    modifier = Modifier.padding(24.dp)
                )
            }
        } else {
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding)
                    .verticalScroll(rememberScrollState())
                    .padding(16.dp),
                verticalArrangement =
                    Arrangement.spacedBy(12.dp)
            ) {
                Text(
                    "Đơn #${order.id.take(8)}",
                    fontSize = 22.sp,
                    fontWeight = FontWeight.Bold
                )

                Text("Ngày đặt: ${formatOrderDate(order.createdAt)}")

                Text(
                    "Trạng thái: ${order.effectiveDisplayStatusLabel}",
                    color = MaterialTheme.colorScheme.primary,
                    fontWeight = FontWeight.Bold
                )

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceEvenly
                ) {
                    TextButton(onClick = onTrackingClick) { Text("Theo dõi giao hàng") }
                    if (order.status == "DELIVERED" || order.orderStatus.name == "DELIVERED") {
                        TextButton(onClick = onRatingClick) { Text("Đánh giá") }
                    }
                    TextButton(onClick = onReorderClick) { Text("Đặt lại") }
                }

                if (!order.rejectionReason.isNullOrBlank()) {
                    Text(
                        "Lý do từ chối: ${order.rejectionReason}",
                        color = MaterialTheme.colorScheme.error
                    )
                }

                val paySummary = order.paymentSummary
                if (paySummary != null && paySummary.refundStatusDisplayLabel != null) {
                    Text(
                        "Hoàn tiền: ${paySummary.refundStatusDisplayLabel}",
                        color = if (paySummary.isPermanentFailure || paySummary.needsReconciliation) {
                            MaterialTheme.colorScheme.error
                        } else {
                            MaterialTheme.colorScheme.primary
                        },
                        style = MaterialTheme.typography.bodySmall,
                        fontWeight = FontWeight.SemiBold
                    )
                } else if (order.orderStatus == com.example.d2cfooddelivery.model.OrderStatus.REFUND_PENDING) {
                    Text(
                        "Yêu cầu hoàn tiền mô phỏng đang chờ cửa hàng xử lý.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                } else if (order.orderStatus == com.example.d2cfooddelivery.model.OrderStatus.REFUNDED) {
                    Text(
                        "Lưu ý: Đây là quy trình hoàn tiền mô phỏng trên hệ thống thử nghiệm, không phát sinh giao dịch ngân hàng thực tế.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }

                HorizontalDivider()

                Text(
                    "Thông tin giao hàng",
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold
                )

                Text("Người nhận: ${order.customerName}")
                Text("Số điện thoại: ${order.phone}")
                Text("Địa chỉ: ${order.address}")
                Text("Khu vực: ${order.zoneName}")

                Text(
                    "Phương thức thanh toán: " + (
                        order.paymentSummary?.paymentMethodLabel ?: if (order.paymentMethod == "COD") {
                            "Thanh toán khi nhận hàng (COD)"
                        } else {
                            "Trả trước (mô phỏng - không giao dịch thật)"
                        }
                    )
                )

                order.paymentSummary?.let { pay ->
                    Text(
                        "Trạng thái thanh toán: ${pay.paymentStatusDisplayLabel}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }

                HorizontalDivider()

                Text(
                    "Danh sách món",
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold
                )

                order.items.forEach { item ->
                    Card(
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Row(
                            modifier = Modifier.padding(14.dp),
                            verticalAlignment = Alignment.Top
                        ) {
                            FoodThumbnail(
                                foodId = item.foodId,
                                foodName = item.foodName,
                                modifier = Modifier.size(54.dp),
                                shape = RoundedCornerShape(10.dp)
                            )

                            Spacer(Modifier.width(12.dp))

                            Column(
                                modifier = Modifier.weight(1f),
                                verticalArrangement = Arrangement.spacedBy(5.dp)
                            ) {
                                Text(
                                    item.foodName,
                                    fontWeight = FontWeight.Bold
                                )

                                Text("Kích cỡ: ${item.sizeName}")

                                if (item.toppings.isNotEmpty()) {
                                    Text(
                                        "Topping: " +
                                            item.toppings.joinToString {
                                                it.name
                                            }
                                    )
                                }

                                if (item.note.isNotBlank()) {
                                    Text(
                                        "Ghi chú: ${item.note}",
                                        color = MaterialTheme.colorScheme.error
                                    )
                                }

                                Text(
                                    "${formatVnd(item.unitPrice)} × " +
                                        "${item.quantity}"
                                )

                                Text(
                                    formatVnd(item.totalPrice),
                                    fontWeight = FontWeight.Bold
                                )
                            }
                        }
                    }
                }

                HorizontalDivider()

                Text(
                    "Chi tiết thanh toán",
                    fontSize = 18.sp,
                    fontWeight = FontWeight.Bold
                )

                DetailPriceRow(
                    "Tiền món",
                    formatVnd(order.subtotal)
                )

                if (!order.voucherCode.isNullOrBlank()) {
                    Text("Voucher: ${order.voucherCode}")
                }

                DetailPriceRow(
                    "Giảm giá",
                    "-${formatVnd(order.discount)}"
                )

                DetailPriceRow(
                    "Phí vận chuyển",
                    formatVnd(order.shippingFee)
                )

                HorizontalDivider()

                DetailPriceRow(
                    "Tổng thanh toán",
                    formatVnd(order.total),
                    bold = true
                )

                order.paymentSummary?.let { pay ->
                    if (pay.hasPaymentContractFields) {
                        HorizontalDivider()
                        Text(
                            "Tóm tắt tài chính (Tách biệt trạng thái giao hàng)",
                            fontSize = 15.sp,
                            fontWeight = FontWeight.SemiBold
                        )
                        pay.paidAmount?.let { paid ->
                            val paidLabel = if (pay.paymentIsSimulated) {
                                "Số tiền đã thu (mô phỏng)"
                            } else {
                                "Số tiền đã thu"
                            }
                            DetailPriceRow(paidLabel, formatVnd(paid))
                        }
                        pay.refundStatusDisplayLabel?.let { rLabel ->
                            Text(
                                "Trạng thái hoàn tiền: $rLabel",
                                style = MaterialTheme.typography.bodySmall,
                                color = if (pay.isPermanentFailure || pay.needsReconciliation) {
                                    MaterialTheme.colorScheme.error
                                } else {
                                    MaterialTheme.colorScheme.primary
                                }
                            )
                        }
                        pay.refundAmount?.let { reqAmt ->
                            DetailPriceRow("Số tiền yêu cầu hoàn", formatVnd(reqAmt))
                        }
                        pay.refundedAmount?.let { refundedAmt ->
                            DetailPriceRow("Số tiền đã hoàn (mô phỏng)", formatVnd(refundedAmt))
                        }
                        if (pay.isLegacyUnverified) {
                            Text(
                                "Đơn trả trước cũ trước khi nâng cấp — chưa có giao dịch thanh toán xác minh.",
                                fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                        if (pay.isPermanentFailure) {
                            Text(
                                "Hoàn tiền tự động thất bại vĩnh viễn (${pay.refundErrorCode ?: "PERMANENT_FAILURE"}). Vui lòng liên hệ hỗ trợ.",
                                fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.error
                            )
                        } else if (pay.needsReconciliation) {
                            Text(
                                "Chưa xác định kết quả hoàn tiền. Cửa hàng cần đối soát giao dịch.",
                                fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.error
                            )
                        }
                        if (pay.paymentIsSimulated && pay.isPrepaid) {
                            Text(
                                "Lưu ý: Thanh toán và hoàn tiền trả trước trên ứng dụng là mô phỏng, không phát sinh giao dịch ngân hàng thực tế.",
                                fontSize = 12.sp,
                                color = MaterialTheme.colorScheme.onSurfaceVariant
                            )
                        }
                    }
                }

                if (order.isMock) {
                    Text(
                        "Đơn hàng demo – chưa đồng bộ backend.",
                        fontSize = 12.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }

                Spacer(Modifier.height(16.dp))
            }
        }
    }
}

@Composable
private fun DetailPriceRow(
    label: String,
    value: String,
    bold: Boolean = false
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween
    ) {
        Text(
            label,
            fontWeight = if (bold) {
                FontWeight.Bold
            } else {
                FontWeight.Normal
            }
        )

        Text(
            value,
            fontWeight = if (bold) {
                FontWeight.Bold
            } else {
                FontWeight.Normal
            }
        )
    }
}
