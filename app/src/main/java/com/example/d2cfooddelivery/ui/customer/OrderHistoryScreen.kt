package com.example.d2cfooddelivery.ui.customer

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.RefundStatus
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

@Composable
fun OrderHistoryScreen(
    orders: List<DemoOrder>,
    onBack: () -> Unit,
    onOrderClick: (String) -> Unit
) {
    val sortedOrders = orders.sortedByDescending {
        it.createdAt
    }

    Scaffold(
        topBar = {
            Surface(
                color = MaterialTheme.colorScheme.primaryContainer
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(12.dp),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    TextButton(onClick = onBack) {
                        Text("← Quay lại")
                    }

                    Text(
                        text = "Lịch sử đơn hàng",
                        fontSize = 20.sp,
                        fontWeight = FontWeight.Bold
                    )
                }
            }
        }
    ) { innerPadding ->

        if (sortedOrders.isEmpty()) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding),
                contentAlignment = Alignment.Center
            ) {
                Text("Bạn chưa có đơn hàng nào")
            }
        } else {
            LazyColumn(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding),
                contentPadding = PaddingValues(16.dp),
                verticalArrangement =
                    Arrangement.spacedBy(12.dp)
            ) {
                items(
                    items = sortedOrders,
                    key = { it.id }
                ) { order ->
                    OrderHistoryCard(
                        order = order,
                        onClick = {
                            onOrderClick(order.id)
                        }
                    )
                }
            }
        }
    }
}

@Composable
private fun OrderHistoryCard(
    order: DemoOrder,
    onClick: () -> Unit
) {
    Card(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(
            modifier = Modifier.padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)
        ) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement =
                    Arrangement.SpaceBetween
            ) {
                Text(
                    text = "Đơn #${order.id.take(8)}",
                    fontWeight = FontWeight.Bold
                )

                Text(
                    text = order.effectiveDisplayStatusLabel,
                    color = MaterialTheme.colorScheme.primary,
                    fontSize = 12.sp
                )
            }

            Text(
                text = formatOrderDate(order.createdAt),
                fontSize = 13.sp,
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            Text(
                text = "${order.items.sumOf { it.quantity }} món"
            )

            order.paymentSummary?.let { pay ->
                if (pay.isPrepaid || pay.refundStatus != RefundStatus.NONE || pay.isLegacyUnverified) {
                    val statusLine = pay.refundStatusDisplayLabel ?: pay.paymentStatusDisplayLabel
                    Text(
                        text = statusLine,
                        fontSize = 12.sp,
                        color = if (pay.isPermanentFailure || pay.needsReconciliation) {
                            MaterialTheme.colorScheme.error
                        } else {
                            MaterialTheme.colorScheme.onSurfaceVariant
                        }
                    )
                }
            }

            HorizontalDivider()

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement =
                    Arrangement.SpaceBetween
            ) {
                Text("Tổng thanh toán")

                Text(
                    text = formatVnd(order.total),
                    fontWeight = FontWeight.Bold
                )
            }

            Text(
                text = "Nhấn để xem chi tiết",
                color = MaterialTheme.colorScheme.primary,
                fontSize = 12.sp
            )
        }
    }
}

fun formatOrderDate(timestamp: Long): String {
    val formatter = SimpleDateFormat(
        "dd/MM/yyyy HH:mm",
        Locale.forLanguageTag("vi-VN")
    )
    return formatter.format(Date(timestamp))
}
