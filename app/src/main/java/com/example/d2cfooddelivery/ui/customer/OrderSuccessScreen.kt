package com.example.d2cfooddelivery.ui.customer

import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.d2cfooddelivery.model.DemoOrder

@Composable
fun OrderSuccessScreen(
    order: DemoOrder?,
    onBackToMenu: () -> Unit
) {
    Scaffold { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .padding(24.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally
        ) {
            Text("✓", fontSize = 64.sp)

            Spacer(Modifier.height(16.dp))

            Text(
                "Đặt hàng demo thành công!",
                fontSize = 23.sp,
                fontWeight = FontWeight.Bold
            )

            Spacer(Modifier.height(12.dp))

            Text(
                "Đơn hàng đã được lưu trên thiết bị.",
                color = MaterialTheme.colorScheme.onSurfaceVariant
            )

            if (order != null) {
                Spacer(Modifier.height(20.dp))

                Text("Mã đơn: ${order.id.take(8)}")

                Text("Trạng thái: ${order.status}")

                Text(
                    "Tổng tiền: ${formatVnd(order.total)}",
                    fontWeight = FontWeight.Bold
                )
            }

            Spacer(Modifier.height(32.dp))

            Button(onClick = onBackToMenu) {
                Text("Về thực đơn")
            }
        }
    }
}
