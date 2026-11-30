package com.example.d2cfooddelivery.ui.customer

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.d2cfooddelivery.model.CartItem
import com.example.d2cfooddelivery.model.CartTopping
import com.example.d2cfooddelivery.model.Food
import com.example.d2cfooddelivery.ui.common.FoodThumbnail

@Composable
fun FoodDetailScreen(
    food: Food,
    onBack: () -> Unit,
    onAddToCart: (CartItem) -> Unit
) {
    var selectedSizeId by rememberSaveable(food.id) {
        mutableIntStateOf(food.sizes.first().id)
    }

    var selectedToppingIds by rememberSaveable(food.id) {
        mutableStateOf(listOf<Int>())
    }

    var quantity by rememberSaveable(food.id) {
        mutableIntStateOf(1)
    }

    var note by rememberSaveable(food.id) {
        mutableStateOf("")
    }

    val selectedSize = food.sizes.first {
        it.id == selectedSizeId
    }

    val toppingTotal = food.toppings
        .filter { it.id in selectedToppingIds }
        .sumOf { it.price }

    val unitPrice = food.basePrice +
            selectedSize.extraPrice + toppingTotal

    val totalPrice = unitPrice * quantity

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
                        text = "Chi tiết món ăn",
                        fontWeight = FontWeight.Bold
                    )
                }
            }
        },
        bottomBar = {
            Surface(
                shadowElevation = 8.dp
            ) {
                Button(
                    onClick = {
                        val selectedToppings = food.toppings
                            .filter { it.id in selectedToppingIds }
                            .map {
                                CartTopping(
                                    id = it.id,
                                    name = it.name,
                                    price = it.price
                                )
                            }

                        val cartItem = CartItem(
                            foodId = food.id,
                            foodName = food.name,
                            emoji = food.emoji,
                            basePrice = food.basePrice,
                            sizeId = selectedSize.id,
                            sizeName = selectedSize.name,
                            sizeExtraPrice = selectedSize.extraPrice,
                            toppings = selectedToppings,
                            note = note,
                            quantity = quantity
                        )

                        onAddToCart(cartItem)
                    },
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(16.dp)
                        .height(52.dp)
                ) {
                    Text(
                        "Thêm vào giỏ - ${formatVnd(totalPrice)}"
                    )
                }
            }
        }
    ) { innerPadding ->

        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .verticalScroll(rememberScrollState())
                .padding(16.dp)
        ) {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .height(200.dp),
                contentAlignment = Alignment.Center
            ) {
                FoodThumbnail(
                    foodId = food.id,
                    foodName = food.name,
                    modifier = Modifier.fillMaxSize(),
                    shape = RoundedCornerShape(16.dp)
                )
            }

            Text(
                text = food.name,
                fontSize = 26.sp,
                fontWeight = FontWeight.Bold
            )

            Spacer(Modifier.height(8.dp))

            Text(
                text = food.description,
                color = MaterialTheme.colorScheme
                    .onSurfaceVariant
            )

            Spacer(Modifier.height(12.dp))

            Text(
                text = "Giá từ ${formatVnd(food.basePrice)}",
                color = MaterialTheme.colorScheme.primary,
                fontWeight = FontWeight.Bold
            )

            HorizontalDivider(
                modifier = Modifier.padding(vertical = 20.dp)
            )

            Text(
                text = "Chọn kích cỡ (bắt buộc)",
                fontWeight = FontWeight.Bold,
                fontSize = 18.sp
            )

            food.sizes.forEach { size ->
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    RadioButton(
                        selected = selectedSizeId == size.id,
                        onClick = {
                            selectedSizeId = size.id
                        }
                    )

                    Text(
                        text = size.name,
                        modifier = Modifier.weight(1f)
                    )

                    Text(
                        text = "+${formatVnd(size.extraPrice)}"
                    )
                }
            }

            HorizontalDivider(
                modifier = Modifier.padding(vertical = 16.dp)
            )

            Text(
                text = "Topping (không bắt buộc)",
                fontWeight = FontWeight.Bold,
                fontSize = 18.sp
            )

            if (food.toppings.isEmpty()) {
                Text(
                    text = "Món này không có topping.",
                    modifier = Modifier.padding(vertical = 12.dp)
                )
            }

            food.toppings.forEach { topping ->
                val checked =
                    topping.id in selectedToppingIds

                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    Checkbox(
                        checked = checked,
                        onCheckedChange = { isChecked ->
                            selectedToppingIds = if (isChecked) {
                                selectedToppingIds + topping.id
                            } else {
                                selectedToppingIds - topping.id
                            }
                        }
                    )

                    Text(
                        text = topping.name,
                        modifier = Modifier.weight(1f)
                    )

                    Text("+${formatVnd(topping.price)}")
                }
            }

            HorizontalDivider(
                modifier = Modifier.padding(vertical = 16.dp)
            )

            Text(
                text = "Ghi chú cho quán",
                fontWeight = FontWeight.Bold,
                fontSize = 18.sp
            )

            Spacer(Modifier.height(8.dp))

            OutlinedTextField(
                value = note,
                onValueChange = { note = it },
                placeholder = {
                    Text("Ví dụ: Không hành, ít cay...")
                },
                modifier = Modifier.fillMaxWidth(),
                minLines = 2,
                maxLines = 3
            )

            Spacer(Modifier.height(20.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement =
                    Arrangement.SpaceBetween
            ) {
                Text(
                    text = "Số lượng",
                    fontWeight = FontWeight.Bold
                )

                Row(
                    verticalAlignment = Alignment.CenterVertically
                ) {
                    OutlinedButton(
                        onClick = {
                            if (quantity > 1) quantity--
                        },
                        enabled = quantity > 1
                    ) {
                        Text("-")
                    }

                    Text(
                        text = "$quantity",
                        modifier = Modifier.padding(12.dp)
                    )

                    OutlinedButton(
                        onClick = { quantity++ }
                    ) {
                        Text("+")
                    }
                }
            }

            Spacer(Modifier.height(24.dp))
        }
    }
}
