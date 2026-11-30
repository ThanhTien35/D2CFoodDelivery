package com.example.d2cfooddelivery.ui.customer

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.d2cfooddelivery.network.RatingRequest
import com.example.d2cfooddelivery.network.RetrofitClient
import com.example.d2cfooddelivery.viewmodel.RemoteViewModel
import com.example.d2cfooddelivery.viewmodel.errorText
import kotlinx.coroutines.launch
import retrofit2.HttpException

@Composable
fun RatingScreen(orderId: Int, onBack: () -> Unit) {
    val api = remember { RetrofitClient.trackingApi }
    val scope = rememberCoroutineScope()
    var stars by remember(orderId) { mutableIntStateOf(5) }
    var comment by remember(orderId) { mutableStateOf("") }
    var message by remember(orderId) { mutableStateOf("") }
    var saved by remember(orderId) { mutableStateOf(false) }
    var busy by remember(orderId) { mutableStateOf(false) }
    LaunchedEffect(orderId) {
        try {
            val existing = api.rating(orderId, RemoteViewModel.DEMO_CUSTOMER_ID)
            stars = existing.stars
            comment = existing.comment
            saved = true
        } catch (e: HttpException) {
            if (e.code() != 404) message = errorText(e)
        } catch (e: Exception) {
            message = errorText(e)
        }
    }
    Column(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
        TextButton(onClick = onBack) { Text("← Quay lại") }
        Text("Đánh giá đơn #$orderId", style = MaterialTheme.typography.titleLarge)
        Row {
            (1..5).forEach { value ->
                TextButton(onClick = { if (!saved) stars = value }, enabled = !saved) {
                    Text(if (value <= stars) "★" else "☆")
                }
            }
        }
        OutlinedTextField(value = comment,
            onValueChange = { if (it.length <= 500) comment = it },
            label = { Text("Nhận xét (không bắt buộc)") },
            enabled = !saved, modifier = Modifier.fillMaxWidth())
        Button(enabled = !busy && !saved, onClick = {
            busy = true
            scope.launch {
                try {
                    api.rate(orderId, RatingRequest(RemoteViewModel.DEMO_CUSTOMER_ID, stars, comment))
                    saved = true
                    message = "Đánh giá đã được lưu"
                } catch (e: Exception) {
                    message = errorText(e)
                } finally { busy = false }
            }
        }) { Text(if (saved) "Đã đánh giá" else "Gửi đánh giá") }
        if (message.isNotBlank()) Text(message)
    }
}
