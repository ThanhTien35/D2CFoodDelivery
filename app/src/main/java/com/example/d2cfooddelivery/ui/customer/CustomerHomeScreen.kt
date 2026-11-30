package com.example.d2cfooddelivery.ui.customer

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.d2cfooddelivery.model.Food
import com.example.d2cfooddelivery.ui.common.FoodThumbnail
import java.text.NumberFormat
import java.util.Locale

@Composable
fun CustomerHomeScreen(
    foods: List<Food>,
    loading: Boolean,
    error: String,
    cartCount: Int,
    onRetry: () -> Unit,
    onFoodClick: (Int) -> Unit,
    onCartClick: () -> Unit,
    onOrderHistoryClick: () -> Unit,
    onLogout: () -> Unit
) {
    var searchText by rememberSaveable {
        mutableStateOf("")
    }

    var selectedCategory by rememberSaveable {
        mutableStateOf("Tất cả")
    }

    val categories = listOf("Tất cả") +
        foods.map { it.category }.distinct()

    val filteredFoods = foods.filter { food ->
        (selectedCategory == "Tất cả" ||
            food.category == selectedCategory) &&
            food.name.contains(
                searchText.trim(),
                ignoreCase = true
            )
    }

    Scaffold(
        topBar = {
            Surface(
                color = MaterialTheme.colorScheme.primaryContainer
            ) {
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp)
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement =
                            Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            "D2C Food",
                            fontWeight = FontWeight.Bold
                        )

                        TextButton(onClick = onLogout) {
                            Text("Logout")
                        }
                    }

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement =
                            Arrangement.SpaceEvenly
                    ) {
                        TextButton(onClick = onOrderHistoryClick) {
                            Text("Đơn hàng")
                        }

                        TextButton(onClick = onCartClick) {
                            Text("Giỏ ($cartCount)")
                        }

                        TextButton(onClick = onRetry) {
                            Text("Tải lại")
                        }
                    }
                }
            }
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
        ) {
            OutlinedTextField(
                value = searchText,
                onValueChange = { searchText = it },
                label = { Text("Tìm kiếm món ăn") },
                singleLine = true,
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(16.dp)
            )

            LazyRow(
                contentPadding = PaddingValues(
                    horizontal = 16.dp
                ),
                horizontalArrangement =
                    Arrangement.spacedBy(8.dp)
            ) {
                items(categories) { category ->
                    FilterChip(
                        selected = selectedCategory == category,
                        onClick = {
                            selectedCategory = category
                        },
                        label = { Text(category) }
                    )
                }
            }

            if (loading) {
                LinearProgressIndicator(
                    modifier = Modifier.fillMaxWidth()
                )
            }

            if (error.isNotBlank()) {
                Text(
                    error,
                    color = MaterialTheme.colorScheme.error,
                    modifier = Modifier.padding(16.dp)
                )
            }

            Text(
                "Thực đơn (${filteredFoods.size} món)",
                fontWeight = FontWeight.Bold,
                fontSize = 18.sp,
                modifier = Modifier.padding(16.dp)
            )

            if (!loading && filteredFoods.isEmpty()) {
                Box(
                    modifier = Modifier.fillMaxSize(),
                    contentAlignment = Alignment.Center
                ) {
                    Text("Không có món ăn phù hợp")
                }
            } else {
                LazyColumn(
                    contentPadding = PaddingValues(16.dp),
                    verticalArrangement =
                        Arrangement.spacedBy(12.dp)
                ) {
                    items(
                        filteredFoods,
                        key = { it.id }
                    ) { food ->
                        Card(
                            modifier = Modifier
                                .fillMaxWidth()
                                .clickable {
                                    onFoodClick(food.id)
                                },
                            shape = RoundedCornerShape(16.dp)
                        ) {
                            Row(
                                modifier = Modifier.padding(16.dp),
                                verticalAlignment =
                                    Alignment.CenterVertically
                            ) {
                                FoodThumbnail(
                                    foodId = food.id,
                                    foodName = food.name,
                                    modifier = Modifier.size(68.dp),
                                    shape = RoundedCornerShape(12.dp)
                                )

                                Spacer(Modifier.width(16.dp))

                                Column {
                                    Text(
                                        food.name,
                                        fontWeight = FontWeight.Bold
                                    )

                                    Text(
                                        food.description,
                                        maxLines = 2,
                                        overflow =
                                            TextOverflow.Ellipsis,
                                        fontSize = 13.sp
                                    )

                                    Spacer(Modifier.height(6.dp))

                                    Text(
                                        formatVnd(food.basePrice),
                                        color = MaterialTheme
                                            .colorScheme.primary,
                                        fontWeight = FontWeight.Bold
                                    )
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}

fun formatVnd(amount: Int): String {
    val formatter = NumberFormat.getNumberInstance(
        Locale.forLanguageTag("vi-VN")
    )
    return "${formatter.format(amount)} ₫"
}
