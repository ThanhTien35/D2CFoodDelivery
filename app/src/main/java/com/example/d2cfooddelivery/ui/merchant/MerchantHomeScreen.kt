package com.example.d2cfooddelivery.ui.merchant

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.OrderStatus
import com.example.d2cfooddelivery.model.RefundStatus
import com.example.d2cfooddelivery.model.ShippingProvenance
import com.example.d2cfooddelivery.model.orderStatusLabel
import com.example.d2cfooddelivery.ui.customer.formatOrderDate
import com.example.d2cfooddelivery.ui.customer.formatVnd

@Composable
fun MerchantHomeScreen(
    orders: List<DemoOrder>,
    loading: Boolean,
    busy: Boolean,
    error: String,
    newOrderCount: Int,
    onClearNewOrderAlert: () -> Unit,
    onRefresh: () -> Unit,
    onManageMenu: () -> Unit,
    onStoreSettings: () -> Unit,
    onCallShipper: (String) -> Unit,
    onMockDriver: (String) -> Unit,
    onUpdateStatus: (String, String, String?) -> Unit,
    onOrderClick: (String) -> Unit,
    onLogout: () -> Unit,
    refundBusyOrderIds: Set<Int> = emptySet(),
    onReconcileRefund: (String) -> Unit = {}
) {
    var rejectingId by remember {
        mutableStateOf<String?>(null)
    }
    var reason by remember {
        mutableStateOf("")
    }

    Scaffold(
        topBar = {
            Surface(
                modifier = Modifier.fillMaxWidth(),
                color = MaterialTheme.colorScheme.secondaryContainer
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(12.dp)
                ) {
                    Text(
                        "Merchant Orders – API",
                        fontWeight = FontWeight.Bold
                    )

                    Row {
                        TextButton(onClick = onRefresh) {
                            Text("Tải lại")
                        }
                        TextButton(onClick = onManageMenu) {
                            Text("Quản lý menu")
                        }
                        TextButton(onClick = onStoreSettings) {
                            Text("Cửa hàng")
                        }
                        TextButton(onClick = onLogout) {
                            Text("Logout")
                        }
                    }
                }
            }
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
        ) {
            if (loading || busy) {
                LinearProgressIndicator(
                    modifier = Modifier.fillMaxWidth()
                )
            }

            if (error.isNotBlank()) {
                Text(
                    error,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(16.dp)
                )
            }

            if (newOrderCount > 0) {
                Card(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 16.dp, vertical = 8.dp),
                    colors = CardDefaults.cardColors(
                        containerColor =
                            MaterialTheme.colorScheme.primaryContainer
                    )
                ) {
                    Column(
                        modifier = Modifier.padding(16.dp)
                    ) {
                        Text(
                            "🔔 Có $newOrderCount đơn hàng mới!",
                            fontWeight = FontWeight.Bold
                        )

                        Spacer(Modifier.height(8.dp))

                        Text(
                            "Vui lòng kiểm tra và xác nhận đơn hàng."
                        )

                        TextButton(
                            onClick = onClearNewOrderAlert
                        ) {
                            Text("Đã xem")
                        }
                    }
                }
            }

            Text(
                "Đơn chờ: ${
                    orders.count {
                        it.status.equals("PENDING", ignoreCase = true)
                    }
                }",
                modifier = Modifier.padding(16.dp),
                fontWeight = FontWeight.Bold
            )

            if (orders.isEmpty() && !loading) {
                Text(
                    "Chưa có đơn hàng",
                    modifier = Modifier.padding(16.dp)
                )
            }

            LazyColumn(
                contentPadding = PaddingValues(16.dp),
                verticalArrangement =
                    Arrangement.spacedBy(12.dp)
            ) {
                items(
                    orders.sortedByDescending { it.createdAt },
                    key = { it.id }
                ) { order ->
                    Card(
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(
                            modifier = Modifier.padding(16.dp),
                            verticalArrangement =
                                Arrangement.spacedBy(8.dp)
                        ) {
                            Text(
                                "Đơn #${order.id}",
                                fontWeight = FontWeight.Bold
                            )

                            Text(formatOrderDate(order.createdAt))
                            Text("Khách: ${order.customerName}")
                            Text(
                                "Trạng thái: ${order.effectiveDisplayStatusLabel}"
                            )
                            if (order.deliverySummary?.hasShipment == true) {
                                Text(
                                    "Chuẩn bị món: ${order.orderStatus.label}",
                                    style = MaterialTheme.typography.bodySmall
                                )
                            }

                            order.items.forEach { item ->
                                Text(
                                    "${item.quantity} × ${item.foodName} " +
                                        "(${item.sizeName})"
                                )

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
                                        "⚠ Ghi chú: ${item.note}",
                                        color = MaterialTheme
                                            .colorScheme.error,
                                        fontWeight = FontWeight.Bold
                                    )
                                }
                            }

                            Text(
                                "Tổng: ${formatVnd(order.total)}",
                                fontWeight = FontWeight.Bold
                            )

                            order.paymentSummary?.let { pay ->
                                Text(
                                    "Thanh toán: ${pay.paymentStatusDisplayLabel}",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant
                                )
                                pay.refundStatusDisplayLabel?.let { rLabel ->
                                    Text(
                                        "Hoàn tiền: $rLabel",
                                        style = MaterialTheme.typography.bodySmall,
                                        color = if (pay.isPermanentFailure || pay.needsReconciliation) {
                                            MaterialTheme.colorScheme.error
                                        } else {
                                            MaterialTheme.colorScheme.primary
                                        }
                                    )
                                }
                            }

                            TextButton(
                                onClick = {
                                    onOrderClick(order.id)
                                }
                            ) {
                                Text("Xem chi tiết")
                            }

                            val summary = order.deliverySummary
                            val rawUpper = order.status.trim().uppercase()
                            val isPending = rawUpper == "PENDING"
                            val isConfirmed = rawUpper == "CONFIRMED"
                            val isPreparing = rawUpper == "PREPARING"
                            val isReady = rawUpper == "READY"
                            val isMockAdvanceStatus = rawUpper in setOf("DRIVER_ASSIGNED", "AT_PICKUP", "DELIVERING")
                            val hasShipOrAttempt = summary?.isEffectiveDispatchBlocked == true

                            when {
                                summary?.canViewExistingShipment == true -> {
                                    val canMockAdvance =
                                        !order.shippingProvider.equals("AhaMove", ignoreCase = true) &&
                                            order.shippingEnvironment?.startsWith("AHAMOVE_", ignoreCase = true) != true &&
                                            order.shippingProvenance == ShippingProvenance.MOCK &&
                                            isMockAdvanceStatus
                                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                        TextButton(onClick = { onCallShipper(order.id) }) { Text("Xem vận đơn") }
                                        if (canMockAdvance) {
                                            TextButton(onClick = { onMockDriver(order.id) }) { Text("Mô phỏng tài xế") }
                                        }
                                    }
                                }
                                summary?.needsReconciliation == true || summary?.isCreationInProgress == true -> {
                                    TextButton(onClick = { onCallShipper(order.id) }) {
                                        Text(if (summary.needsReconciliation) "Cần đối soát" else "Xem trạng thái")
                                    }
                                }
                                isPending -> {
                                    Button(
                                        enabled = !busy,
                                        onClick = { onUpdateStatus(order.id, "accept", null) }
                                    ) { Text("Chấp nhận") }
                                    if (!hasShipOrAttempt) {
                                        OutlinedButton(
                                            enabled = !busy,
                                            onClick = {
                                                rejectingId = order.id
                                                reason = ""
                                            }
                                        ) { Text("Từ chối") }
                                    }
                                }
                                isConfirmed -> {
                                    Button(
                                        enabled = !busy,
                                        onClick = { onUpdateStatus(order.id, "prepare", null) }
                                    ) { Text("Bắt đầu chuẩn bị") }
                                }
                                isPreparing -> {
                                    Button(
                                        enabled = !busy,
                                        onClick = { onUpdateStatus(order.id, "ready", null) }
                                    ) { Text("Đã đóng gói") }
                                }
                                isReady -> {
                                    Button(
                                        enabled = !busy,
                                        onClick = { onCallShipper(order.id) }
                                    ) { Text("Gọi tài xế") }
                                }
                                isMockAdvanceStatus -> {
                                    val canMockAdvance =
                                        !order.shippingProvider.equals("AhaMove", ignoreCase = true) &&
                                            order.shippingEnvironment?.startsWith("AHAMOVE_", ignoreCase = true) != true &&
                                            order.shippingProvenance == ShippingProvenance.MOCK
                                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                        TextButton(onClick = { onCallShipper(order.id) }) { Text("Xem vận đơn") }
                                        if (canMockAdvance) {
                                            TextButton(onClick = { onMockDriver(order.id) }) { Text("Mô phỏng tài xế") }
                                        }
                                    }
                                }
                                rawUpper == "REFUND_PENDING" ||
                                    order.paymentSummary?.canRetryRefund == true ||
                                    order.paymentSummary?.needsReconciliation == true ||
                                    order.paymentSummary?.isInProgress == true ||
                                    order.paymentSummary?.isPermanentFailure == true -> {
                                    if (!order.rejectionReason.isNullOrBlank()) {
                                        Text(
                                            "Lý do từ chối: ${order.rejectionReason}",
                                            color = MaterialTheme.colorScheme.error
                                        )
                                    }
                                    val pay = order.paymentSummary
                                    val orderRefundBusy = order.id.toIntOrNull()?.let { it in refundBusyOrderIds } == true
                                    when {
                                        pay?.needsReconciliation == true -> {
                                            Button(
                                                enabled = !busy && !orderRefundBusy,
                                                onClick = { onReconcileRefund(order.id) }
                                            ) { Text("Đối soát hoàn tiền") }
                                        }
                                        pay?.isInProgress == true -> {
                                            Text(
                                                "Đang xử lý hoàn tiền (mô phỏng)...",
                                                color = MaterialTheme.colorScheme.primary
                                            )
                                        }
                                        pay?.isPermanentFailure == true -> {
                                            Text(
                                                "Hoàn tiền thất bại vĩnh viễn — cần hỗ trợ thủ công (${pay.refundErrorCode ?: "PERMANENT_FAILURE"})",
                                                color = MaterialTheme.colorScheme.error,
                                                style = MaterialTheme.typography.bodySmall
                                            )
                                        }
                                        pay == null || !pay.hasPaymentContractFields || pay.canRetryRefund -> {
                                            val btnLabel = if (pay?.refundStatus == RefundStatus.RETRYABLE_FAILURE) {
                                                "Thử lại hoàn tiền (Mô phỏng)"
                                            } else {
                                                "Xử lý hoàn tiền (Mô phỏng)"
                                            }
                                            Button(
                                                enabled = !busy && !orderRefundBusy,
                                                onClick = { onUpdateStatus(order.id, "refund", null) }
                                            ) { Text(btnLabel) }
                                        }
                                    }
                                }
                                rawUpper == "REFUNDED" -> {
                                    if (!order.rejectionReason.isNullOrBlank()) {
                                        Text(
                                            "Lý do từ chối: ${order.rejectionReason}",
                                            color = MaterialTheme.colorScheme.error
                                        )
                                    }
                                    Text(
                                        "Đã hoàn tiền (mô phỏng)",
                                        color = MaterialTheme.colorScheme.primary,
                                        fontWeight = FontWeight.Bold
                                    )
                                    order.paymentSummary?.refundedAmount?.let { refunded ->
                                        Text(
                                            "Số tiền đã hoàn: ${formatVnd(refunded)}",
                                            style = MaterialTheme.typography.bodySmall
                                        )
                                    }
                                }
                                else -> {
                                    if (rawUpper in setOf("SHIPMENT_CREATED", "SEARCHING_DRIVER", "COMPLETED_UNVERIFIED", "PROVIDER_UNKNOWN", "RETURNING", "RETURNED")) {
                                        TextButton(onClick = { onCallShipper(order.id) }) {
                                            Text("Xem vận đơn")
                                        }
                                    }
                                    if (!order.rejectionReason.isNullOrBlank()) {
                                        Text(
                                            "Lý do từ chối: ${order.rejectionReason}",
                                            color = MaterialTheme.colorScheme.error
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    if (rejectingId != null) {
        AlertDialog(
            onDismissRequest = {
                rejectingId = null
            },
            title = { Text("Từ chối đơn hàng") },
            text = {
                OutlinedTextField(
                    value = reason,
                    onValueChange = { reason = it },
                    label = { Text("Lý do từ chối") }
                )
            },
            confirmButton = {
                TextButton(
                    enabled = reason.isNotBlank() && !busy,
                    onClick = {
                        rejectingId?.let { id ->
                            onUpdateStatus(
                                id,
                                "reject",
                                reason.trim()
                            )
                        }
                        rejectingId = null
                    }
                ) {
                    Text("Xác nhận")
                }
            },
            dismissButton = {
                TextButton(
                    onClick = { rejectingId = null }
                ) {
                    Text("Hủy")
                }
            }
        )
    }
}
