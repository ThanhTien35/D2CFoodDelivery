package com.example.d2cfooddelivery.ui.merchant

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import com.example.d2cfooddelivery.network.*
import com.example.d2cfooddelivery.viewmodel.errorText
import kotlinx.coroutines.launch

@Composable
fun StoreOperationsScreen(onBack: () -> Unit) {
    val api = remember { RetrofitClient.storeApi }
    val scope = rememberCoroutineScope()
    var status by remember { mutableStateOf<StoreStatusDto?>(null) }
    var selected by remember { mutableStateOf("OPEN") }
    var busyDuration by remember { mutableStateOf(30) }
    var hours by remember { mutableStateOf<Map<String, StoreHoursDto?>>(emptyMap()) }
    var dateInput by remember { mutableStateOf("") }
    var customDateInput by remember { mutableStateOf("") }
    var customOpenInput by remember { mutableStateOf("09:00") }
    var customCloseInput by remember { mutableStateOf("18:00") }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf("") }
    val days = listOf("Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật")

    suspend fun load() {
        try {
            val data = api.getSettings()
            status = data
            selected = data.status
            hours = data.weekly_hours
            error = ""
        } catch (e: Exception) { error = errorText(e) }
    }
    fun action(block: suspend () -> StoreStatusDto) {
        if (busy) return
        scope.launch {
            busy = true
            try {
                val data = block()
                status = data
                selected = data.status
                hours = data.weekly_hours
                error = ""
            } catch (e: Exception) { error = errorText(e) }
            finally { busy = false }
        }
    }
    LaunchedEffect(Unit) { load() }

    Scaffold(topBar = {
        Surface(color = MaterialTheme.colorScheme.primaryContainer) {
            Row(Modifier.fillMaxWidth().padding(8.dp)) {
                TextButton(onClick = onBack) { Text("← Quay lại") }
                Text("Cài đặt cửa hàng", modifier = Modifier.padding(14.dp))
            }
        }
    }) { pad ->
        Column(Modifier.fillMaxSize().padding(pad).verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)) {
            if (busy) LinearProgressIndicator(Modifier.fillMaxWidth())
            if (error.isNotBlank()) Text(error, color = MaterialTheme.colorScheme.error)
            Text("Trạng thái hiện tại: ${status?.reason ?: "Đang tải"}")
            Text("Giờ địa phương: ${status?.local_time.orEmpty()}")
            status?.busy_until?.let {
                Text("Tạm dừng đến: $it", color = MaterialTheme.colorScheme.primary)
            }
            Text("Trạng thái cửa hàng", style = MaterialTheme.typography.titleMedium)
            listOf("OPEN" to "Mở cửa", "BUSY" to "Đang bận", "CLOSED" to "Đóng cửa").forEach { (value,label) ->
                Row(verticalAlignment = Alignment.CenterVertically) {
                    RadioButton(selected = selected == value, onClick = { selected = value })
                    Text(label, modifier = Modifier.clickable { selected = value })
                }
            }
            if (selected == "BUSY") {
                Column(Modifier.padding(start = 16.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text("Thời lượng bận:", style = MaterialTheme.typography.bodyMedium)
                    listOf(
                        15 to "15 phút",
                        30 to "30 phút",
                        60 to "1 giờ",
                        1440 to "1 ngày"
                    ).forEach { (dur, label) ->
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            RadioButton(selected = busyDuration == dur, onClick = { busyDuration = dur })
                            Text(label, modifier = Modifier.clickable { busyDuration = dur })
                        }
                    }
                }
            }
            HorizontalDivider()
            Text("Giờ hoạt động (giờ Việt Nam)", style = MaterialTheme.typography.titleMedium)
            days.forEachIndexed { i, name ->
                val key = i.toString()
                val interval = hours[key]
                Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                    Text(name)
                    Row {
                        Checkbox(checked = interval != null, onCheckedChange = { checked ->
                            hours = hours + (key to if (checked) StoreHoursDto("08:00", "22:00") else null)
                        })
                        Text("Hoạt động", modifier = Modifier.padding(top = 12.dp))
                    }
                    if (interval != null) {
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedTextField(value = interval.open, onValueChange = { text ->
                                hours = hours + (key to interval.copy(open = text))
                            }, label = { Text("Mở HH:mm") }, singleLine = true, modifier = Modifier.weight(1f))
                            OutlinedTextField(value = interval.close, onValueChange = { text ->
                                hours = hours + (key to interval.copy(close = text))
                            }, label = { Text("Đóng HH:mm") }, singleLine = true, modifier = Modifier.weight(1f))
                        }
                    }
                }
                HorizontalDivider()
            }
            Button(enabled = !busy && hours.size == 7, onClick = {
                action { api.saveSettings(StoreWriteDto(selected, hours, if (selected == "BUSY") busyDuration else null)) }
            }, modifier = Modifier.fillMaxWidth()) { Text("Lưu trạng thái và lịch hoạt động") }
            Text("Ngày nghỉ đặc biệt", style = MaterialTheme.typography.titleMedium)
            OutlinedTextField(value = dateInput, onValueChange = { dateInput = it },
                label = { Text("YYYY-MM-DD") }, singleLine = true, modifier = Modifier.fillMaxWidth())
            Button(enabled = !busy && dateInput.isNotBlank(), onClick = {
                action { api.addClosure(StoreClosureDto(dateInput.trim())) }
            }) { Text("Thêm ngày nghỉ") }
            status?.closed_dates?.forEach { date ->
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                    Text(date, modifier = Modifier.padding(top = 12.dp))
                    TextButton(enabled = !busy, onClick = {
                        action { api.removeClosure(date) }
                    }) { Text("Xóa") }
                }
            }
            HorizontalDivider()
            Text("Lịch hoạt động tùy chỉnh", style = MaterialTheme.typography.titleMedium)
            OutlinedTextField(
                value = customDateInput,
                onValueChange = { customDateInput = it },
                label = { Text("Ngày áp dụng (YYYY-MM-DD)") },
                singleLine = true,
                modifier = Modifier.fillMaxWidth()
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = customOpenInput,
                    onValueChange = { customOpenInput = it },
                    label = { Text("Giờ mở cửa") },
                    singleLine = true,
                    modifier = Modifier.weight(1f)
                )
                OutlinedTextField(
                    value = customCloseInput,
                    onValueChange = { customCloseInput = it },
                    label = { Text("Giờ đóng cửa") },
                    singleLine = true,
                    modifier = Modifier.weight(1f)
                )
            }
            Button(
                enabled = !busy && customDateInput.isNotBlank(),
                onClick = {
                    val validationErr = validateCustomScheduleInput(
                        customDateInput,
                        customOpenInput,
                        customCloseInput
                    )
                    if (validationErr != null) {
                        error = validationErr
                    } else {
                        action {
                            api.upsertCustomHours(
                                StoreCustomHoursDto(
                                    date = customDateInput.trim(),
                                    open = customOpenInput.trim(),
                                    close = customCloseInput.trim()
                                )
                            )
                        }
                    }
                }
            ) { Text("Lưu lịch") }
            val savedCustom = status?.safeCustomHours()?.toSortedMap().orEmpty()
            val closedSet = status?.closed_dates?.toSet().orEmpty()
            savedCustom.forEach { (date, interval) ->
                Column(Modifier.fillMaxWidth()) {
                    Row(
                        Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text("$date: ${interval.open} - ${interval.close}")
                        Row {
                            TextButton(enabled = !busy, onClick = {
                                customDateInput = date
                                customOpenInput = interval.open
                                customCloseInput = interval.close
                            }) { Text("Sửa") }
                            TextButton(enabled = !busy, onClick = {
                                action { api.removeCustomHours(date) }
                            }) { Text("Xóa lịch tùy chỉnh") }
                        }
                    }
                    if (date in closedSet) {
                        Text(
                            "Cảnh báo: Ngày $date cũng đang nằm trong Ngày nghỉ đặc biệt (ngày nghỉ được ưu tiên).",
                            color = MaterialTheme.colorScheme.error,
                            style = MaterialTheme.typography.bodySmall
                        )
                    }
                }
            }
            Text("Lưu ý: Chỉ chấp nhận đơn khi OPEN, trong giờ hoạt động và không thuộc ngày nghỉ.",
                style = MaterialTheme.typography.bodySmall)
        }
    }
}
