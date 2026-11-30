package com.example.d2cfooddelivery.ui.customer

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.d2cfooddelivery.network.ReorderDto
import com.example.d2cfooddelivery.network.RetrofitClient
import com.example.d2cfooddelivery.viewmodel.RemoteViewModel
import com.example.d2cfooddelivery.viewmodel.errorText

@Composable
fun ReorderScreen(
    orderId: Int,
    onBack: () -> Unit,
    onAddToCart: (ReorderDto) -> Unit
) {
    val api = remember { RetrofitClient.trackingApi }
    var preview by remember(orderId) { mutableStateOf<ReorderDto?>(null) }
    var error by remember(orderId) { mutableStateOf("") }
    var loading by remember(orderId) { mutableStateOf(true) }
    var refresh by remember(orderId) { mutableIntStateOf(0) }
    LaunchedEffect(orderId, refresh) {
        loading = true
        try {
            preview = api.reorder(orderId, RemoteViewModel.DEMO_CUSTOMER_ID)
            error = ""
        } catch (e: Exception) { error = errorText(e) }
        finally { loading = false }
    }
    Column(Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        TextButton(onClick = onBack) { Text("← Quay lại") }
        Text("Đặt lại đơn #$orderId", style = MaterialTheme.typography.titleLarge)
        if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
        if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
        TextButton(onClick = { refresh++ }) { Text("Tải lại") }
        val data = preview
        if (data != null) {
            Text(data.warning)
            LazyColumn(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                items(data.items) { item ->
                    Card(Modifier.fillMaxWidth()) {
                        Column(Modifier.padding(12.dp)) {
                            Text("${item.quantity} × ${item.foodName} – ${item.sizeName}")
                            if (item.toppingNames.isNotEmpty()) Text(item.toppingNames.joinToString())
                            if (item.note.isNotBlank()) Text("Ghi chú: ${item.note}")
                            Text("Đơn giá hiện tại: ${formatVnd(item.currentUnitPrice)}")
                        }
                    }
                }
            }
            Text("Tạm tính món: ${formatVnd(data.subtotal)}")
            Button(onClick = { onAddToCart(data) }, modifier = Modifier.fillMaxWidth()) {
                Text("Thêm tất cả vào giỏ")
            }
        }
    }
}
