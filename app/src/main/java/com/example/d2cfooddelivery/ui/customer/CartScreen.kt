package com.example.d2cfooddelivery.ui.customer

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
import com.example.d2cfooddelivery.model.CartItem
import com.example.d2cfooddelivery.ui.common.FoodThumbnail

@Composable
fun CartScreen(
    cartItems: List<CartItem>,
    onBack: () -> Unit,
    onCheckout: () -> Unit,
    onIncrease: (String) -> Unit,
    onDecrease: (String) -> Unit,
    onRemove: (String) -> Unit
) {
    val subtotal = cartItems.sumOf { it.totalPrice }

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
                        text = "Giỏ hàng",
                        fontSize = 20.sp,
                        fontWeight = FontWeight.Bold
                    )
                }
            }
        },
        bottomBar = {
            Surface(shadowElevation = 8.dp) {
                Column(
                    modifier = Modifier.padding(16.dp)
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement =
                            Arrangement.SpaceBetween
                    ) {
                        Text(
                            "Tạm tính",
                            fontWeight = FontWeight.Bold
                        )

                        Text(
                            formatVnd(subtotal),
                            fontWeight = FontWeight.Bold,
                            color = MaterialTheme.colorScheme.primary
                        )
                    }

                    Spacer(Modifier.height(12.dp))

                    Button(
                        onClick = onCheckout,
                        enabled = cartItems.isNotEmpty(),
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(52.dp)
                    ) {
                        Text("Tiến hành thanh toán")
                    }
                }
            }
        }
    ) { innerPadding ->

        if (cartItems.isEmpty()) {
            Box(
                modifier = Modifier
                    .fillMaxSize()
                    .padding(innerPadding),
                contentAlignment = Alignment.Center
            ) {
                Text("Giỏ hàng của bạn đang trống")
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
                    items = cartItems,
                    key = { it.cartItemId }
                ) { item ->
                    CartItemCard(
                        item = item,
                        onIncrease = {
                            onIncrease(item.cartItemId)
                        },
                        onDecrease = {
                            onDecrease(item.cartItemId)
                        },
                        onRemove = {
                            onRemove(item.cartItemId)
                        }
                    )
                }
            }
        }
    }
}

@Composable
private fun CartItemCard(
    item: CartItem,
    onIncrease: () -> Unit,
    onDecrease: () -> Unit,
    onRemove: () -> Unit
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(16.dp)
    ) {
        Column(
            modifier = Modifier.padding(16.dp)
        ) {
            Row(
                verticalAlignment = Alignment.CenterVertically
            ) {
                FoodThumbnail(
                    foodId = item.foodId,
                    foodName = item.foodName,
                    modifier = Modifier.size(52.dp),
                    shape = RoundedCornerShape(10.dp)
                )

                Spacer(Modifier.width(12.dp))

                Column(
                    modifier = Modifier.weight(1f)
                ) {
                    Text(
                        text = item.foodName,
                        fontWeight = FontWeight.Bold,
                        fontSize = 17.sp
                    )

                    Text(
                        text = item.sizeName,
                        fontSize = 13.sp
                    )
                }

                TextButton(onClick = onRemove) {
                    Text("Xóa")
                }
            }

            if (item.toppings.isNotEmpty()) {
                Spacer(Modifier.height(8.dp))

                Text(
                    text = "Topping: " +
                        item.toppings.joinToString {
                            it.name
                        },
                    fontSize = 13.sp
                )
            }

            if (item.note.isNotBlank()) {
                Spacer(Modifier.height(4.dp))

                Text(
                    text = "Ghi chú: ${item.note}",
                    fontSize = 13.sp
                )
            }

            Spacer(Modifier.height(12.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement =
                    Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = formatVnd(item.totalPrice),
                    fontWeight = FontWeight.Bold,
                    color = MaterialTheme.colorScheme.primary
                )

                Row(
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    OutlinedButton(
                        onClick = onDecrease,
                        enabled = item.quantity > 1
                    ) {
                        Text("-")
                    }

                    Text(
                        text = "${item.quantity}",
                        modifier = Modifier.padding(
                            horizontal = 12.dp
                        )
                    )

                    OutlinedButton(onClick = onIncrease) {
                        Text("+")
                    }
                }
            }
        }
    }
}
