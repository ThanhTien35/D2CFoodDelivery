package com.example.d2cfooddelivery.ui.merchant

import android.content.Intent
import android.net.Uri
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.example.d2cfooddelivery.model.DeliveryShipment
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.FeeReconciliationStatus
import com.example.d2cfooddelivery.model.LocalShipmentStatus
import com.example.d2cfooddelivery.model.ShipmentProvenance
import com.example.d2cfooddelivery.model.ShippingProvenance
import com.example.d2cfooddelivery.model.orderStatusLabel
import com.example.d2cfooddelivery.viewmodel.DeliveryPhase
import com.example.d2cfooddelivery.viewmodel.DeliveryUiState
import com.example.d2cfooddelivery.viewmodel.RemoteViewModel
import java.text.NumberFormat
import java.util.Locale

private fun formatCurrency(amount: Int): String =
    NumberFormat.getNumberInstance(Locale.forLanguageTag("vi-VN")).format(amount)

@Composable
fun CallShipperScreen(
    orderId: Int,
    order: DemoOrder? = null,
    remoteViewModel: RemoteViewModel = viewModel(),
    onBack: () -> Unit
) {
    val state by remoteViewModel.deliveryState.collectAsState()
    var note by remember(orderId) { mutableStateOf("") }

    LaunchedEffect(orderId) {
        remoteViewModel.initDeliveryForOrder(orderId, order)
    }

    val currentState: DeliveryUiState = if (state.orderId == orderId) {
        state
    } else {
        DeliveryUiState(orderId = orderId, order = order, phase = DeliveryPhase.LOADING_EXISTING)
    }

    Scaffold(topBar = {
        Surface(color = MaterialTheme.colorScheme.primaryContainer) {
            Row(Modifier.fillMaxWidth().padding(12.dp)) {
                TextButton(onClick = onBack) { Text("← Quay lại") }
                Text("Điều phối giao hàng · Đơn #$orderId", Modifier.padding(12.dp), fontWeight = FontWeight.Bold)
            }
        }
    }) { padding ->
        Column(
            Modifier.fillMaxSize().padding(padding).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            if (currentState.isBusy) {
                LinearProgressIndicator(Modifier.fillMaxWidth())
            }

            if (order != null) {
                Card(Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                        Text("Thông tin đơn hàng", fontWeight = FontWeight.Bold)
                        Text("Trạng thái đơn: ${orderStatusLabel(order.status)}")
                        Text("Người nhận: ${order.customerName}")
                        Text("Địa chỉ: ${order.address}")
                        Text("Phí giao hàng đã chốt: ${formatCurrency(order.shippingFee)} ₫")
                        Text("Tổng thu khách: ${formatCurrency(order.total)} ₫")
                    }
                }
            }

            currentState.error?.let { err ->
                Card(
                    Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.errorContainer)
                ) {
                    Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text(err.message, color = MaterialTheme.colorScheme.onErrorContainer, fontWeight = FontWeight.Medium)
                        err.trackingReference?.let { Text("Mã tham chiếu: $it", style = MaterialTheme.typography.bodySmall) }
                        err.providerOrderId?.let { Text("Mã đối tác: $it", style = MaterialTheme.typography.bodySmall) }
                        if (err.originalFee != null && err.currentFee != null) {
                            Text(
                                "Phí đã chốt: ${formatCurrency(err.originalFee)} ₫ · Phí báo giá lại: ${formatCurrency(err.currentFee)} ₫",
                                style = MaterialTheme.typography.bodySmall
                            )
                        }
                    }
                }
            }

            val shipment = currentState.shipment
            if (shipment != null) {
                currentState.syncMessage?.let { msg ->
                    Card(
                        Modifier.fillMaxWidth(),
                        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.secondaryContainer)
                    ) {
                        Text(msg, Modifier.padding(12.dp), style = MaterialTheme.typography.bodyMedium)
                    }
                }
                ShipmentDetailsCard(
                    s = shipment,
                    isBusy = currentState.isBusy,
                    onRefreshLocal = { remoteViewModel.initDeliveryForOrder(orderId, order) },
                    onSyncAhaMove = { remoteViewModel.syncShipmentWithAhaMove(orderId) }
                )
            } else {
                when (currentState.phase) {
                    DeliveryPhase.LOADING_EXISTING, DeliveryPhase.IDLE -> {
                        Text("Đang kiểm tra trạng thái vận đơn...")
                    }
                    DeliveryPhase.NOT_ELIGIBLE -> {
                        Text("Chỉ gọi tài xế khi đơn đã đóng gói (READY).")
                        TextButton(onClick = { remoteViewModel.initDeliveryForOrder(orderId, order) }) {
                            Text("Kiểm tra lại")
                        }
                    }
                    DeliveryPhase.FEE_MISMATCH_PRE_CREATE -> {
                        Text(
                            "Chưa gửi yêu cầu tạo vận đơn vì phí vận chuyển hiện tại đã thay đổi. Tổng tiền khách xác nhận không bị thay đổi.",
                            color = MaterialTheme.colorScheme.error
                        )
                        TextButton(onClick = { remoteViewModel.initDeliveryForOrder(orderId, order) }) {
                            Text("Kiểm tra lại vận đơn")
                        }
                    }
                    DeliveryPhase.CREATION_IN_PROGRESS,
                    DeliveryPhase.UNKNOWN_OUTCOME,
                    DeliveryPhase.RECONCILING,
                    DeliveryPhase.RECONCILIATION_CONFLICT,
                    DeliveryPhase.INSUFFICIENT_EVIDENCE -> {
                        UncertainOutcomeSection(
                            state = currentState,
                            onCheckExisting = { remoteViewModel.initDeliveryForOrder(orderId, order) },
                            onReconcile = { remoteViewModel.reconcileShipment(orderId) }
                        )
                    }
                    DeliveryPhase.READY_FOR_DISPATCH,
                    DeliveryPhase.SUBMITTING,
                    DeliveryPhase.PROVIDER_OR_CONFIG_ERROR,
                    DeliveryPhase.PRE_DISPATCH_ERROR -> {
                        val isExplicitMockOrder = order?.shippingProvenance == ShippingProvenance.MOCK &&
                            !order.shippingProvider.equals("AhaMove", ignoreCase = true)
                        Text("Chỉ gọi tài xế khi đơn đã đóng gói (READY).")
                        OutlinedTextField(
                            value = note,
                            onValueChange = { if (it.length <= 500) note = it },
                            label = { Text("Ghi chú giao hàng cho tài xế") },
                            modifier = Modifier.fillMaxWidth(),
                            minLines = 2,
                            enabled = !currentState.isBusy
                        )
                        Button(
                            enabled = !currentState.isBusy && !currentState.hasUncertainOutcome,
                            modifier = Modifier.fillMaxWidth(),
                            onClick = { remoteViewModel.callShipper(orderId, note.trim()) }
                        ) {
                            Text(
                                when {
                                    currentState.phase == DeliveryPhase.SUBMITTING -> "Đang tạo vận đơn..."
                                    isExplicitMockOrder -> "Gọi tài xế (Mock)"
                                    else -> "Gọi tài xế giao hàng"
                                }
                            )
                        }
                        if (currentState.phase == DeliveryPhase.PROVIDER_OR_CONFIG_ERROR ||
                            currentState.phase == DeliveryPhase.PRE_DISPATCH_ERROR
                        ) {
                            TextButton(
                                enabled = !currentState.isBusy,
                                onClick = { remoteViewModel.initDeliveryForOrder(orderId, order) }
                            ) { Text("Kiểm tra vận đơn hiện có") }
                        }
                    }
                    else -> {
                        TextButton(onClick = { remoteViewModel.initDeliveryForOrder(orderId, order) }) {
                            Text("Tải lại thông tin vận đơn")
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun UncertainOutcomeSection(
    state: DeliveryUiState,
    onCheckExisting: () -> Unit,
    onReconcile: () -> Unit
) {
    Card(
        Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.secondaryContainer)
    ) {
        Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            val title = when (state.phase) {
                DeliveryPhase.CREATION_IN_PROGRESS -> "Đang xử lý tạo vận đơn"
                DeliveryPhase.RECONCILING -> "Đang đối soát vận đơn với đối tác..."
                DeliveryPhase.RECONCILIATION_CONFLICT -> "Xung đột dữ liệu đối soát vận đơn"
                DeliveryPhase.INSUFFICIENT_EVIDENCE -> "Chưa đủ bằng chứng xác thực vận đơn"
                else -> "Chưa xác định kết quả tạo vận đơn"
            }
            Text(title, fontWeight = FontWeight.Bold)
            state.reconciliation?.let { rec ->
                Text(rec.message)
                Text("Mã tham chiếu: ${rec.trackingReference}", style = MaterialTheme.typography.bodySmall)
                rec.providerOrderId?.let { Text("Mã đối tác: $it", style = MaterialTheme.typography.bodySmall) }
            }
            Text(
                "Hệ thống không tự động tạo vận đơn mới để tránh trùng lặp. Vui lòng kiểm tra hoặc đối soát.",
                style = MaterialTheme.typography.bodySmall
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(enabled = !state.isBusy, onClick = onCheckExisting) {
                    Text("Kiểm tra vận đơn")
                }
                Button(enabled = !state.isBusy, onClick = onReconcile) {
                    Text("Đối soát vận đơn")
                }
            }
        }
    }
}

@Composable
private fun ShipmentDetailsCard(
    s: DeliveryShipment,
    isBusy: Boolean,
    onRefreshLocal: () -> Unit,
    onSyncAhaMove: () -> Unit
) {
    val context = LocalContext.current
    val isRealAhaMove = s.provenance == ShipmentProvenance.AHAMOVE_STAGING ||
        s.provenance == ShipmentProvenance.AHAMOVE_PRODUCTION
    val canManualSync = s.provenance == ShipmentProvenance.AHAMOVE_STAGING && !s.providerOrderId.isNullOrBlank()
    val titleText = when {
        s.localStatus == LocalShipmentStatus.SEARCHING_DRIVER -> "Đang tìm tài xế"
        s.provenance == ShipmentProvenance.LOCAL_MOCK -> "Vận đơn mô phỏng (Mock)"
        isRealAhaMove -> "Vận đơn ${s.provider ?: "AhaMove"}"
        else -> "Thông tin vận đơn"
    }

    Text(titleText, style = MaterialTheme.typography.titleLarge)
    Text("Mã tham chiếu: ${s.trackingCode}")
    s.providerOrderId?.let { Text("Mã vận đơn đối tác: $it", fontWeight = FontWeight.Bold) }
    Text("Đơn vị: ${s.provider ?: "Chưa xác định"}")
    s.providerEnvironment?.let { Text("Môi trường: $it", style = MaterialTheme.typography.bodySmall) }
    Text("Trạng thái: ${orderStatusLabel(s.rawLocalStatus)}")
    s.rawProviderStatus?.let { Text("Trạng thái đối tác: $it", style = MaterialTheme.typography.bodySmall) }
    s.lastSyncedAt?.let { Text("Đồng bộ lần cuối: $it", style = MaterialTheme.typography.bodySmall) }

    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(enabled = !isBusy, onClick = onRefreshLocal) {
            Text("Làm mới thông tin")
        }
        if (canManualSync) {
            Button(enabled = !isBusy, onClick = onSyncAhaMove) {
                Text(if (isBusy) "Đang đồng bộ..." else "Đồng bộ với AhaMove")
            }
        }
    }

    s.trustedTrackingUrl?.let { url ->
        OutlinedButton(
            onClick = {
                val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
                context.startActivity(intent)
            }
        ) {
            Text("Theo dõi trên AhaMove")
        }
    }

    HorizontalDivider()
    Text("Thông tin tài xế", fontWeight = FontWeight.Bold)
    if (s.localStatus == LocalShipmentStatus.SEARCHING_DRIVER && !s.driver.hasAnyDriverField) {
        Text("Chưa có tài xế nhận đơn")
    } else {
        Text("Họ tên: ${s.driver.name ?: "Chưa có thông tin"}")
        Text("Số điện thoại: ${s.driver.phone ?: "Chưa có thông tin"}")
        Text("Biển số xe: ${s.driver.plate ?: "Chưa có thông tin"}")
        val phone = s.driver.phone
        if (!phone.isNullOrBlank()) {
            OutlinedButton(
                onClick = {
                    val dialIntent = Intent(Intent.ACTION_DIAL, Uri.parse("tel:$phone"))
                    context.startActivity(dialIntent)
                }
            ) {
                Text("Gọi tài xế")
            }
        }
    }

    HorizontalDivider()
    Text("Đối soát phí & COD", fontWeight = FontWeight.Bold)
    Text("Tiền COD: ${formatCurrency(s.codAmount)} ₫", fontWeight = FontWeight.Bold)
    if (s.providerFeeSnapshot != null) {
        Text("Phí đối tác ghi nhận: ${formatCurrency(s.providerFeeSnapshot)} ₫")
    } else {
        Text("Chưa có thông tin phí thực tế")
    }
    if (s.feeReconciliationStatus == FeeReconciliationStatus.MISMATCH) {
        Text(
            "Cảnh báo: Phí đối tác chênh lệch với phí đã chốt, cần đối soát chênh lệch. Tổng tiền khách không thay đổi.",
            color = MaterialTheme.colorScheme.error,
            fontWeight = FontWeight.Medium
        )
    }

    HorizontalDivider()
    Text("Điểm lấy hàng", fontWeight = FontWeight.Bold)
    Text("${s.pickupName} · ${s.pickupPhone}")
    Text(s.pickupAddress)
    HorizontalDivider()
    Text("Điểm giao hàng", fontWeight = FontWeight.Bold)
    Text("${s.recipientName} · ${s.recipientPhone}")
    Text(s.recipientAddress)
    Text("Ghi chú giao: ${s.deliveryNote.ifBlank { "Không có" }}")
    if (s.provenance == ShipmentProvenance.LOCAL_MOCK) {
        Text("Đây là tài xế DEMO, không phải yêu cầu giao hàng thật.", color = MaterialTheme.colorScheme.secondary)
    }
}
