package com.example.d2cfooddelivery.ui.customer

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.d2cfooddelivery.network.RetrofitClient
import com.example.d2cfooddelivery.network.StoreStatusDto
import com.example.d2cfooddelivery.network.apiErrorMessage

/** Use on Checkout; always revalidate server-side on POST /orders. */
@Composable
fun StoreAvailabilityBanner(
    refreshKey: Int,
    onAvailabilityChanged: (Boolean) -> Unit
) {
    var status by remember { mutableStateOf<StoreStatusDto?>(null) }
    var error by remember { mutableStateOf<String?>(null) }
    var loading by remember { mutableStateOf(true) }

    LaunchedEffect(refreshKey) {
        loading = true
        error = null
        onAvailabilityChanged(false) // fail closed while loading
        try {
            val response = RetrofitClient.storeApi.getStatus()
            status = response
            onAvailabilityChanged(response.is_accepting_orders)
        } catch (e: Exception) {
            status = null
            error = apiErrorMessage(e)
            onAvailabilityChanged(false)
        } finally {
            loading = false
        }
    }

    Card(modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.padding(12.dp)) {
            when {
                loading -> Text("Đang kiểm tra trạng thái cửa hàng...")
                error != null -> Text("Không thể xác nhận cửa hàng: $error")
                status?.is_accepting_orders == true -> Text("Cửa hàng đang nhận đơn")
                else -> Text(status?.reason ?: "Cửa hàng hiện không nhận đơn")
            }
        }
    }
}
