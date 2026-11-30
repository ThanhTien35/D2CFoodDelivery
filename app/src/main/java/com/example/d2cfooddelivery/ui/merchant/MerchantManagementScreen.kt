package com.example.d2cfooddelivery.ui.merchant

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.d2cfooddelivery.ui.common.FoodThumbnail
import com.example.d2cfooddelivery.network.*
import com.example.d2cfooddelivery.viewmodel.errorText
import kotlinx.coroutines.launch

@Composable
fun MerchantManagementScreen(onBack: () -> Unit) {
    val api = remember { RetrofitClient.managementApi }
    val scope = rememberCoroutineScope()
    var foods by remember { mutableStateOf<List<FoodDto>>(emptyList()) }
    var vouchers by remember { mutableStateOf<List<VoucherDto>>(emptyList()) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    var tab by remember { mutableIntStateOf(0) }
    var editor by remember { mutableStateOf<Editor?>(null) }

    suspend fun reload() {
        foods = api.foods()
        vouchers = api.vouchers()
    }
    fun runAction(action: suspend () -> Unit) {
        scope.launch {
            if (busy) return@launch
            busy = true; error = ""
            try { action(); reload(); editor = null }
            catch (e: Exception) { error = errorText(e) }
            finally { busy = false }
        }
    }
    LaunchedEffect(Unit) {
        busy = true
        try { reload() } catch (e: Exception) { error = errorText(e) }
        finally { busy = false }
    }

    Scaffold(topBar = {
        Surface(color = MaterialTheme.colorScheme.primaryContainer) {
            Row(Modifier.fillMaxWidth().padding(12.dp)) {
                TextButton(onClick = onBack) { Text("← Quay lại") }
                Text("Quản lý Merchant", modifier = Modifier.padding(12.dp), fontWeight = FontWeight.Bold)
            }
        }
    }) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (error.isNotBlank()) Text(error, Modifier.padding(12.dp), color = MaterialTheme.colorScheme.error)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceEvenly) {
                FilterChip(selected = tab == 0, onClick = { tab = 0 }, label = { Text("Thực đơn") })
                FilterChip(selected = tab == 1, onClick = { tab = 1 }, label = { Text("Voucher") })
                TextButton(onClick = { runAction {} }) { Text("Tải lại") }
            }
            if (tab == 0) {
                Button(onClick = { editor = Editor.Food(null) }, modifier = Modifier.padding(12.dp)) { Text("+ Thêm món") }
                LazyColumn(contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    items(foods, key = { it.id }) { food ->
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                                Row(verticalAlignment = Alignment.CenterVertically) {
                                    FoodThumbnail(
                                        foodId = food.id,
                                        foodName = food.name,
                                        modifier = Modifier.size(44.dp),
                                        shape = RoundedCornerShape(8.dp)
                                    )
                                    Spacer(Modifier.width(10.dp))
                                    Text("${food.name} – ${food.basePrice}đ", fontWeight = FontWeight.Bold)
                                }
                                Text("${food.category} | ${if (food.available) "Đang bán" else "Tạm ẩn"}")
                                Row {
                                    TextButton(onClick = { editor = Editor.Food(food) }) { Text("Sửa món") }
                                    TextButton(enabled = !busy, onClick = {
                                        runAction { api.availability(food.id, AvailabilityDto(!food.available)) }
                                    }) { Text(if (food.available) "Ẩn" else "Hiện") }
                                }
                                Text("Size", fontWeight = FontWeight.Bold)
                                food.sizes.forEach { size ->
                                    Row {
                                        Text("${size.name} (+${size.extraPrice}đ)", modifier = Modifier.weight(1f))
                                        TextButton(onClick = { editor = Editor.Size(food.id, size) }) { Text("Sửa") }
                                        TextButton(enabled = !busy, onClick = { runAction { api.deleteSize(size.id) } }) { Text("Xóa") }
                                    }
                                }
                                TextButton(onClick = { editor = Editor.Size(food.id, null) }) { Text("+ Size") }
                                Text("Topping", fontWeight = FontWeight.Bold)
                                food.toppings.forEach { topping ->
                                    Row {
                                        Text("${topping.name} (+${topping.price}đ)", modifier = Modifier.weight(1f))
                                        TextButton(onClick = { editor = Editor.Topping(food.id, topping) }) { Text("Sửa") }
                                        TextButton(enabled = !busy, onClick = { runAction { api.deleteTopping(topping.id) } }) { Text("Xóa") }
                                    }
                                }
                                TextButton(onClick = { editor = Editor.Topping(food.id, null) }) { Text("+ Topping") }
                            }
                        }
                    }
                }
            } else {
                Button(onClick = { editor = Editor.Voucher(null) }, modifier = Modifier.padding(12.dp)) { Text("+ Tạo voucher") }
                LazyColumn(contentPadding = PaddingValues(12.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    items(vouchers, key = { it.code }) { voucher ->
                        Card(Modifier.fillMaxWidth()) {
                            Column(Modifier.padding(12.dp)) {
                                Text(voucher.code, fontWeight = FontWeight.Bold)
                                Text("${voucher.kind}: ${voucher.value} | Tối thiểu ${voucher.minSubtotal}đ")
                                Text("Đã dùng ${voucher.usedCount}/${voucher.usageLimit}")
                                Row {
                                    TextButton(onClick = { editor = Editor.Voucher(voucher) }) { Text("Chỉnh sửa") }
                                    TextButton(enabled = !busy, onClick = { runAction { api.disableVoucher(voucher.code) } }) { Text("Ngừng sử dụng") }
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    when (val item = editor) {
        is Editor.Food -> FoodEditor(item.food, { editor = null }, { body ->
            runAction { if (item.food == null) api.createFood(body) else api.editFood(item.food.id, body) }
        })
        is Editor.Size -> OptionEditor("Size", item.size?.name ?: "", item.size?.extraPrice ?: 0, { editor = null }) { name, price ->
            runAction {
                if (item.size == null) api.addSize(item.foodId, SizeWriteDto(name, price))
                else api.editSize(item.size.id, SizeWriteDto(name, price))
            }
        }
        is Editor.Topping -> OptionEditor("Topping", item.topping?.name ?: "", item.topping?.price ?: 0, { editor = null }) { name, price ->
            runAction {
                if (item.topping == null) api.addTopping(item.foodId, ToppingWriteDto(name, price))
                else api.editTopping(item.topping.id, ToppingWriteDto(name, price))
            }
        }
        is Editor.Voucher -> VoucherEditor(item.voucher, { editor = null }) { body ->
            runAction {
                if (item.voucher == null) api.createVoucher(body)
                else api.editVoucher(item.voucher.code, VoucherEditDto(body.kind, body.value, body.min_subtotal, body.max_discount, body.expires_at, body.usage_limit))
            }
        }
        null -> Unit
    }
}

private sealed interface Editor {
    data class Food(val food: FoodDto?) : Editor
    data class Size(val foodId: Int, val size: SizeDto?) : Editor
    data class Topping(val foodId: Int, val topping: ToppingDto?) : Editor
    data class Voucher(val voucher: VoucherDto?) : Editor
}

@Composable
private fun FoodEditor(food: FoodDto?, close: () -> Unit, save: (FoodWriteDto) -> Unit) {
    var name by remember(food?.id) { mutableStateOf(food?.name ?: "") }
    var category by remember(food?.id) { mutableStateOf(food?.category ?: "") }
    var emoji by remember(food?.id) { mutableStateOf(food?.emoji ?: "🍽️") }
    var price by remember(food?.id) { mutableStateOf(food?.basePrice?.toString() ?: "") }
    AlertDialog(onDismissRequest = close, title = { Text(if (food == null) "Thêm món" else "Sửa món") },
        text = { Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedTextField(name, { name = it }, label = { Text("Tên món") })
            OutlinedTextField(category, { category = it }, label = { Text("Danh mục") })
            OutlinedTextField(emoji, { emoji = it }, label = { Text("Emoji") })
            OutlinedTextField(price, { price = it }, label = { Text("Giá cơ bản (VND)") })
        } },
        confirmButton = { TextButton(enabled = name.isNotBlank() && category.isNotBlank() && !emoji.isBlank() && (price.toIntOrNull() ?: -1) >= 0, onClick = {
            save(FoodWriteDto(name.trim(), category.trim(), emoji.trim(), price.toInt(), food?.available ?: true))
        }) { Text("Lưu") } }, dismissButton = { TextButton(onClick = close) { Text("Hủy") } })
}

@Composable
private fun OptionEditor(title: String, initialName: String, initialPrice: Int, close: () -> Unit, save: (String, Int) -> Unit) {
    var name by remember(initialName) { mutableStateOf(initialName) }
    var price by remember(initialName) { mutableStateOf(initialPrice.toString()) }
    AlertDialog(onDismissRequest = close, title = { Text(title) },
        text = { Column {
            OutlinedTextField(name, { name = it }, label = { Text("Tên") })
            OutlinedTextField(price, { price = it }, label = { Text("Phụ thu (VND)") })
        } },
        confirmButton = { TextButton(enabled = name.isNotBlank() && (price.toIntOrNull() ?: -1) >= 0, onClick = { save(name.trim(), price.toInt()) }) { Text("Lưu") } },
        dismissButton = { TextButton(onClick = close) { Text("Hủy") } })
}

@Composable
private fun VoucherEditor(voucher: VoucherDto?, close: () -> Unit, save: (VoucherWriteDto) -> Unit) {
    var code by remember(voucher?.code) { mutableStateOf(voucher?.code ?: "") }
    var kind by remember(voucher?.code) { mutableStateOf(voucher?.kind ?: "PERCENT") }
    var value by remember(voucher?.code) { mutableStateOf(voucher?.value?.toString() ?: "10") }
    var minimum by remember(voucher?.code) { mutableStateOf(voucher?.minSubtotal?.toString() ?: "50000") }
    var cap by remember(voucher?.code) { mutableStateOf(voucher?.maxDiscount?.toString() ?: "") }
    var expiry by remember(voucher?.code) { mutableStateOf(voucher?.expiresAt?.take(19) ?: "2028-12-31T23:59:59") }
    var limit by remember(voucher?.code) { mutableStateOf(voucher?.usageLimit?.toString() ?: "100") }
    AlertDialog(onDismissRequest = close, title = { Text(if (voucher == null) "Tạo voucher" else "Sửa voucher") },
        text = { Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
            OutlinedTextField(code, { code = it.uppercase() }, enabled = voucher == null, label = { Text("Mã voucher") })
            Row {
                FilterChip(selected = kind == "PERCENT", onClick = { kind = "PERCENT" }, label = { Text("%") })
                Spacer(Modifier.width(8.dp))
                FilterChip(selected = kind == "FIXED", onClick = { kind = "FIXED" }, label = { Text("VND") })
            }
            OutlinedTextField(value, { value = it }, label = { Text("Giá trị giảm") })
            OutlinedTextField(minimum, { minimum = it }, label = { Text("Đơn tối thiểu") })
            OutlinedTextField(cap, { cap = it }, label = { Text("Giảm tối đa (để trống nếu không giới hạn)") })
            OutlinedTextField(expiry, { expiry = it }, label = { Text("Hết hạn: YYYY-MM-DDTHH:mm:ss") })
            OutlinedTextField(limit, { limit = it }, label = { Text("Giới hạn lượt dùng") })
        } },
        confirmButton = { TextButton(enabled = code.matches(Regex("[A-Z0-9_-]{3,32}")) && (value.toIntOrNull() ?: 0) > 0 && (minimum.toIntOrNull() ?: -1) >= 0 && (limit.toIntOrNull() ?: 0) > 0 && (cap.isBlank() || (cap.toIntOrNull() ?: -1) >= 0) && expiry.length >= 19,
            onClick = { save(VoucherWriteDto(code, kind, value.toInt(), minimum.toInt(), cap.toIntOrNull(), expiry, limit.toInt())) }) { Text("Lưu") } },
        dismissButton = { TextButton(onClick = close) { Text("Hủy") } })
}
