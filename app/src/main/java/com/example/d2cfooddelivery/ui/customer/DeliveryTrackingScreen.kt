package com.example.d2cfooddelivery.ui.customer

import android.Manifest
import android.content.Intent
import android.net.Uri
import android.os.Build
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.example.d2cfooddelivery.data.DeliveryRepository
import com.example.d2cfooddelivery.model.DeliveryTracking
import com.example.d2cfooddelivery.model.LocalShipmentStatus
import com.example.d2cfooddelivery.model.orderStatusLabel
import com.example.d2cfooddelivery.network.TrackingEventDto
import com.example.d2cfooddelivery.notification.DeliveryNotificationHelper
import com.example.d2cfooddelivery.viewmodel.OrderSyncViewModel
import com.example.d2cfooddelivery.viewmodel.errorText
import kotlinx.coroutines.delay
import retrofit2.HttpException

@Composable
fun DeliveryTrackingScreen(orderId: Int, onBack: () -> Unit) {
    val context = LocalContext.current
    val activity = context as? ComponentActivity
    val syncViewModel: OrderSyncViewModel = if (activity != null) viewModel(activity) else viewModel()

    val permissionLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.RequestPermission()
    ) { _ -> }

    LaunchedEffect(Unit) {
        DeliveryNotificationHelper.ensureChannel(context)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            permissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }

    var tracking by remember(orderId) { mutableStateOf<DeliveryTracking?>(null) }
    var error by remember(orderId) { mutableStateOf("") }
    var loading by remember(orderId) { mutableStateOf(true) }
    var refresh by remember(orderId) { mutableIntStateOf(0) }

    LaunchedEffect(orderId, refresh) {
        while (true) {
            val result = DeliveryRepository.getTracking(orderId)
            result.onSuccess { newTracking ->
                tracking = newTracking
                error = ""

                val dtoEvents = newTracking.events.map {
                    TrackingEventDto(
                        id = it.id,
                        shipmentId = it.shipmentId,
                        status = it.rawStatus,
                        message = it.message,
                        createdAt = it.createdAt
                    )
                }
                val lastId = syncViewModel.getOrInitLastEventId(orderId, dtoEvents)
                val newEvents = newTracking.events.filter { it.id > lastId }.sortedBy { it.id }

                val notifRegState = com.example.d2cfooddelivery.notification.NotificationRuntime
                    .coordinator(context).status.value.registrationState
                val useLegacyAlert = com.example.d2cfooddelivery.notification.NotificationAlertPolicy
                    .shouldUseLegacyTrackingAlert(
                        com.example.d2cfooddelivery.notification.NotificationRuntime.isFcmRegistrationEnabled(),
                        notifRegState
                    )
                for (event in newEvents) {
                    if (useLegacyAlert) {
                        DeliveryNotificationHelper.showNotification(
                            context = context,
                            orderId = orderId,
                            eventId = event.id,
                            message = event.message
                        )
                        DeliveryNotificationHelper.vibrateDevice(context)
                    }
                    syncViewModel.updateLastEventId(orderId, event.id)
                }
            }.onFailure { err ->
                error = if (err is HttpException && err.code() == 404) {
                    "Đơn chưa có vận đơn"
                } else {
                    errorText(err)
                }
            }
            loading = false
            if (tracking?.localStatus == LocalShipmentStatus.DELIVERED) break
            delay(5000)
        }
    }

    Scaffold(topBar = {
        Row(Modifier.fillMaxWidth().padding(12.dp)) {
            TextButton(onClick = onBack) { Text("← Quay lại") }
            Text("Theo dõi đơn #$orderId", Modifier.padding(12.dp), fontWeight = FontWeight.Bold)
        }
    }) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
            TextButton(onClick = { refresh++ }) { Text("Làm mới") }
            val data = tracking
            if (data != null) {
                Text("Mã tham chiếu: ${data.trackingCode}")
                data.provider?.let { Text("Đơn vị vận chuyển: $it") }
                data.providerOrderId?.let { Text("Mã vận đơn đối tác: $it") }
                Text("Trạng thái: ${orderStatusLabel(data.rawLocalStatus)}", fontWeight = FontWeight.Bold)
                data.rawProviderStatus?.let { Text("Trạng thái đối tác: $it", style = MaterialTheme.typography.bodySmall) }

                if (data.localStatus == LocalShipmentStatus.SEARCHING_DRIVER && !data.driver.hasAnyDriverField) {
                    Text("Đang tìm tài xế · Chưa có tài xế nhận đơn")
                } else {
                    Text("Tài xế: ${data.driver.name ?: "Chưa có thông tin"}")
                    Text("Biển số xe: ${data.driver.plate ?: "Chưa có thông tin"}")
                    Text("SĐT: ${data.driver.phone ?: "Chưa có thông tin"}")
                    val phone = data.driver.phone
                    if (!phone.isNullOrBlank()) {
                        OutlinedButton(
                            onClick = {
                                context.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:$phone")))
                            }
                        ) { Text("Gọi tài xế") }
                    }
                }

                data.trustedTrackingUrl?.let { url ->
                    OutlinedButton(
                        onClick = {
                            context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                        }
                    ) { Text("Theo dõi trên AhaMove") }
                }

                Spacer(Modifier.height(8.dp))
                Text("Tiến trình", fontWeight = FontWeight.Bold)
                LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    items(data.events, key = { it.id }) { event ->
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(12.dp)) {
                                Text(event.message, fontWeight = FontWeight.Bold)
                                Text(event.createdAt, style = MaterialTheme.typography.bodySmall)
                            }
                        }
                    }
                }
            }
        }
    }
}
