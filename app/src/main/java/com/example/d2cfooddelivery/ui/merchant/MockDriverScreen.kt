package com.example.d2cfooddelivery.ui.merchant

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.example.d2cfooddelivery.data.DeliveryRepository
import com.example.d2cfooddelivery.model.DeliveryShipment
import com.example.d2cfooddelivery.model.DeliveryTracking
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.orderStatusLabel
import com.example.d2cfooddelivery.viewmodel.RemoteViewModel
import com.example.d2cfooddelivery.viewmodel.errorText
import com.example.d2cfooddelivery.viewmodel.isMockDriverAllowed
import kotlinx.coroutines.launch

@Composable
fun MockDriverScreen(
    orderId: Int,
    order: DemoOrder? = null,
    remoteViewModel: RemoteViewModel = viewModel(),
    onBack: () -> Unit
) {
    val scope = rememberCoroutineScope()
    var tracking by remember(orderId) { mutableStateOf<DeliveryTracking?>(null) }
    var shipment by remember(orderId) { mutableStateOf<DeliveryShipment?>(null) }
    var error by remember(orderId) { mutableStateOf("") }
    var busy by remember(orderId) { mutableStateOf(false) }

    LaunchedEffect(orderId) {
        val trkRes = DeliveryRepository.getTracking(orderId)
        trkRes.onSuccess { tracking = it }.onFailure { error = errorText(it) }
        DeliveryRepository.getShipment(orderId).onSuccess { shipment = it }
    }

    val mockAllowed = isMockDriverAllowed(order, shipment, tracking)
    val action = if (mockAllowed) {
        when (tracking?.rawLocalStatus) {
            "DRIVER_ASSIGNED" -> "arrive_pickup" to "Tài xế đã đến cửa hàng"
            "AT_PICKUP" -> "pickup" to "Đã lấy hàng – bắt đầu giao"
            "DELIVERING" -> "deliver" to "Đã giao thành công"
            else -> null
        }
    } else {
        null
    }

    Column(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
        TextButton(onClick = onBack) { Text("← Quay lại") }
        Text("MÔ PHỎNG TÀI XẾ – Đơn #$orderId", style = MaterialTheme.typography.titleLarge)
        Text("Chỉ sử dụng trong demo nội bộ")
        Text("Trạng thái: ${tracking?.let { orderStatusLabel(it.rawLocalStatus) } ?: "Đang tải"}")
        if (!mockAllowed && (tracking != null || shipment != null || order != null)) {
            Text(
                "Không được phép giả lập tiến trình cho vận đơn đối tác hoặc không rõ nguồn gốc.",
                color = MaterialTheme.colorScheme.error
            )
        }
        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
        if (action != null) {
            Button(enabled = !busy, onClick = {
                busy = true
                scope.launch {
                    val res = remoteViewModel.advanceMockDriver(
                        orderId = orderId,
                        action = action.first,
                        order = order,
                        shipment = shipment,
                        tracking = tracking
                    )
                    res.onSuccess {
                        tracking = it
                        error = ""
                    }.onFailure {
                        error = errorText(it)
                    }
                    busy = false
                }
            }) { Text(action.second) }
        } else if (tracking?.rawLocalStatus == "DELIVERED") {
            Text("Đơn đã giao thành công")
        }
    }
}
