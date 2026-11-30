package com.example.d2cfooddelivery.ui.customer

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import com.example.d2cfooddelivery.model.CartItem
import com.example.d2cfooddelivery.network.OrderDto
import com.example.d2cfooddelivery.network.VoucherDto
import com.example.d2cfooddelivery.viewmodel.CheckoutQuoteSnapshot
import com.example.d2cfooddelivery.viewmodel.CheckoutQuoteState
import com.example.d2cfooddelivery.viewmodel.DeliveryLocationState
import com.example.d2cfooddelivery.viewmodel.RemoteViewModel
import com.example.d2cfooddelivery.viewmodel.errorText
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

@Composable
fun CheckoutScreen(
    cartItems: List<CartItem>,
    vouchers: List<VoucherDto>,
    remoteViewModel: RemoteViewModel,
    onBack: () -> Unit,
    onOrderSuccess: (OrderDto) -> Unit
) {
    var customerName by rememberSaveable {
        mutableStateOf("")
    }
    var phone by rememberSaveable {
        mutableStateOf("")
    }
    var address by rememberSaveable {
        mutableStateOf("")
    }
    var paymentMethod by rememberSaveable {
        mutableStateOf("COD")
    }
    var voucherInput by rememberSaveable {
        mutableStateOf("")
    }
    var appliedCode by rememberSaveable {
        mutableStateOf("")
    }
    var message by rememberSaveable {
        mutableStateOf("")
    }
    var storeAccepting by remember {
        mutableStateOf(false)
    }
    var storeRefreshKey by remember {
        mutableIntStateOf(0)
    }

    val quoteState by remoteViewModel.quoteState.collectAsState()
    val submitting by remoteViewModel.orderSubmitting.collectAsState()
    val locationState by remoteViewModel.locationState.collectAsState()

    val confirmedLocation = (locationState as? DeliveryLocationState.Confirmed)?.location

    val scope = rememberCoroutineScope()
    val localGoodsSubtotal = cartItems.sumOf { it.totalPrice }

    val currentSnapshot = remember(
        customerName,
        phone,
        address,
        confirmedLocation,
        paymentMethod,
        appliedCode,
        cartItems
    ) {
        CheckoutQuoteSnapshot.fromCart(
            customerId = RemoteViewModel.DEMO_CUSTOMER_ID,
            customerName = customerName,
            phone = phone,
            address = address,
            lat = confirmedLocation?.latitude,
            lng = confirmedLocation?.longitude,
            paymentMethod = paymentMethod,
            voucherCode = appliedCode.ifBlank { null },
            cartItems = cartItems
        )
    }

    LaunchedEffect(currentSnapshot) {
        remoteViewModel.syncCheckoutSnapshot(currentSnapshot)
    }

    var remainingSeconds by remember { mutableStateOf<Long?>(null) }
    LaunchedEffect(quoteState) {
        val successState = quoteState as? CheckoutQuoteState.Success
        val expiresAtMs = successState?.quote?.expiresAtEpochMs
        if (successState == null || expiresAtMs == null) {
            remainingSeconds = null
            return@LaunchedEffect
        }
        while (true) {
            val left = ((expiresAtMs - System.currentTimeMillis()) / 1000L).coerceAtLeast(0L)
            remainingSeconds = left
            if (left <= 0L) {
                remoteViewModel.checkQuoteExpiration()
                break
            }
            delay(1000L)
        }
    }

    val validQuote = (quoteState as? CheckoutQuoteState.Success)
        ?.takeIf {
            it.requestFingerprint == currentSnapshot.fingerprint() &&
                !it.quote.isExpired()
        }
        ?.quote

    val canRequestQuote = currentSnapshot.isValidForQuote() &&
        quoteState !is CheckoutQuoteState.Loading

    val canPlaceOrder = !submitting &&
        storeAccepting &&
        cartItems.isNotEmpty() &&
        validQuote != null

    Scaffold(
        topBar = {
            Surface(
                color = MaterialTheme.colorScheme.primaryContainer
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(12.dp)
                ) {
                    TextButton(onClick = onBack) {
                        Text("← Quay lại")
                    }

                    Text(
                        "Checkout – FastAPI",
                        modifier = Modifier.padding(top = 12.dp),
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
                    Text(
                        if (validQuote?.total != null) {
                            "Tổng thanh toán: ${formatVnd(validQuote.total)}"
                        } else {
                            "Tiền hàng dự kiến: ${formatVnd(localGoodsSubtotal)} (chưa có báo giá ship)"
                        },
                        fontWeight = FontWeight.Bold
                    )

                    Spacer(Modifier.height(8.dp))

                    Button(
                        enabled = canPlaceOrder,
                        modifier = Modifier.fillMaxWidth(),
                        onClick = {
                            message = ""
                            scope.launch {
                                remoteViewModel.submitCheckoutOrder(
                                    snapshot = currentSnapshot,
                                    storeAccepting = storeAccepting
                                )
                                    .onSuccess {
                                        onOrderSuccess(it)
                                    }
                                    .onFailure {
                                        message = errorText(it)
                                        storeRefreshKey++
                                    }
                            }
                        }
                    ) {
                        Text(
                            if (submitting) "Đang đặt hàng..."
                            else "Xác nhận đặt hàng"
                        )
                    }
                }
            }
        }
    ) { padding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(padding)
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp)
        ) {
            StoreAvailabilityBanner(
                refreshKey = storeRefreshKey,
                onAvailabilityChanged = {
                    storeAccepting = it
                }
            )

            Text(
                "Thông tin giao hàng",
                fontWeight = FontWeight.Bold
            )

            OutlinedTextField(
                value = customerName,
                onValueChange = { customerName = it },
                label = { Text("Tên người nhận") },
                modifier = Modifier.fillMaxWidth()
            )

            OutlinedTextField(
                value = phone,
                onValueChange = { phone = it },
                label = { Text("Số điện thoại") },
                modifier = Modifier.fillMaxWidth()
            )

            OutlinedTextField(
                value = address,
                onValueChange = {
                    address = it
                    remoteViewModel.onDeliveryAddressChanged(it)
                },
                label = { Text("Địa chỉ giao hàng") },
                modifier = Modifier.fillMaxWidth(),
                minLines = 2
            )

            OutlinedButton(
                enabled = address.isNotBlank() && locationState !is DeliveryLocationState.Searching,
                onClick = {
                    remoteViewModel.searchDeliveryLocation(address)
                },
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(
                    if (locationState is DeliveryLocationState.Searching) {
                        "Đang tìm vị trí giao hàng..."
                    } else {
                        "Tìm vị trí giao hàng"
                    }
                )
            }

            when (val locState = locationState) {
                DeliveryLocationState.Idle -> {
                    Text(
                        "Chưa xác nhận vị trí. Bạn có thể tìm vị trí hoặc tiếp tục bằng địa chỉ chưa xác minh.",
                        style = MaterialTheme.typography.bodySmall
                    )
                }

                is DeliveryLocationState.Searching -> {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        CircularProgressIndicator(modifier = Modifier.size(16.dp), strokeWidth = 2.dp)
                        Text("Đang tìm vị trí giao hàng...")
                    }
                }

                is DeliveryLocationState.CandidatesAvailable -> {
                    Card(modifier = Modifier.fillMaxWidth()) {
                        Column(
                            modifier = Modifier.padding(12.dp),
                            verticalArrangement = Arrangement.spacedBy(6.dp)
                        ) {
                            Text("Chọn kết quả phù hợp:", fontWeight = FontWeight.SemiBold)
                            locState.candidates.forEach { cand ->
                                val isSelected = locState.selectedCandidate == cand
                                Row(modifier = Modifier.fillMaxWidth()) {
                                    RadioButton(
                                        selected = isSelected,
                                        onClick = { remoteViewModel.selectLocationCandidate(cand) }
                                    )
                                    Column(modifier = Modifier.padding(top = 8.dp)) {
                                        Text(cand.displayAddress)
                                        Text(
                                            "Tọa độ: ${cand.latitude}, ${cand.longitude}",
                                            style = MaterialTheme.typography.bodySmall
                                        )
                                    }
                                }
                            }
                            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                Button(
                                    enabled = locState.selectedCandidate != null,
                                    onClick = {
                                        val confirmed = remoteViewModel.confirmSelectedLocation()
                                        if (confirmed != null) {
                                            address = confirmed.effectiveAddress
                                        }
                                    }
                                ) {
                                    Text("Xác nhận vị trí")
                                }
                                TextButton(
                                    onClick = { remoteViewModel.confirmAddressOnlyLocation(address) }
                                ) {
                                    Text("Tiếp tục bằng địa chỉ chưa xác minh")
                                }
                            }
                        }
                    }
                }

                is DeliveryLocationState.Confirmed -> {
                    val loc = locState.location
                    Card(modifier = Modifier.fillMaxWidth()) {
                        Column(
                            modifier = Modifier.padding(12.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            if (loc.latitude != null && loc.longitude != null) {
                                Text("Vị trí đã được bạn xác nhận", fontWeight = FontWeight.SemiBold)
                                Text(loc.effectiveAddress)
                                Text(
                                    "Đã cung cấp tọa độ giao hàng (${loc.latitude}, ${loc.longitude}).",
                                    style = MaterialTheme.typography.bodySmall
                                )
                            } else {
                                Text("Tiếp tục bằng địa chỉ chưa xác minh", fontWeight = FontWeight.SemiBold)
                                Text(loc.effectiveAddress)
                            }
                            TextButton(
                                onClick = { remoteViewModel.clearDeliveryLocation(address) }
                            ) {
                                Text("Thay đổi / Xóa vị trí")
                            }
                        }
                    }
                }

                is DeliveryLocationState.NoResults -> {
                    Text(
                        "Không tìm thấy vị trí phù hợp cho địa chỉ này.",
                        color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodySmall
                    )
                    TextButton(onClick = { remoteViewModel.confirmAddressOnlyLocation(address) }) {
                        Text("Tiếp tục bằng địa chỉ chưa xác minh")
                    }
                }

                is DeliveryLocationState.Unavailable -> {
                    Text(
                        "Dịch vụ tìm vị trí không khả dụng trên thiết bị này.",
                        color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodySmall
                    )
                    TextButton(onClick = { remoteViewModel.confirmAddressOnlyLocation(address) }) {
                        Text("Tiếp tục bằng địa chỉ chưa xác minh")
                    }
                }

                is DeliveryLocationState.Error -> {
                    Text(
                        locState.message,
                        color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodySmall
                    )
                    TextButton(onClick = { remoteViewModel.confirmAddressOnlyLocation(address) }) {
                        Text("Tiếp tục bằng địa chỉ chưa xác minh")
                    }
                }
            }

            HorizontalDivider()

            Text(
                "Báo giá vận chuyển",
                fontWeight = FontWeight.Bold
            )

            OutlinedButton(
                enabled = canRequestQuote,
                onClick = {
                    message = ""
                    remoteViewModel.requestShippingQuote(currentSnapshot)
                },
                modifier = Modifier.fillMaxWidth()
            ) {
                Text(
                    when (quoteState) {
                        is CheckoutQuoteState.Loading -> "Đang tính phí giao hàng..."
                        is CheckoutQuoteState.Error -> "Thử lại báo giá"
                        is CheckoutQuoteState.Success,
                        is CheckoutQuoteState.StaleOrExpired -> "Cập nhật báo giá"
                        CheckoutQuoteState.Idle -> "Tính phí giao hàng"
                    }
                )
            }

            if (!currentSnapshot.isValidForQuote()) {
                Text(
                    "Vui lòng nhập đầy đủ tên, số điện thoại hợp lệ (0xxxxxxxxx hoặc 84xxxxxxxxx) và địa chỉ để tính phí vận chuyển.",
                    style = MaterialTheme.typography.bodySmall
                )
            }

            when (val qState = quoteState) {
                CheckoutQuoteState.Idle -> {
                    Text(
                        "Chưa có báo giá vận chuyển. Nhấn \"Tính phí giao hàng\" để nhận báo giá từ Backend.",
                        style = MaterialTheme.typography.bodySmall
                    )
                }

                is CheckoutQuoteState.Loading -> {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                        Text("Đang lấy báo giá vận chuyển từ Backend...")
                    }
                }

                is CheckoutQuoteState.Error -> {
                    Text(
                        "Lỗi báo giá${qState.code?.let { " ($it)" } ?: ""}: ${qState.message}",
                        color = MaterialTheme.colorScheme.error
                    )
                }

                is CheckoutQuoteState.StaleOrExpired -> {
                    Text(
                        qState.reason,
                        color = MaterialTheme.colorScheme.error
                    )
                }

                is CheckoutQuoteState.Success -> {
                    val q = qState.quote
                    Card(modifier = Modifier.fillMaxWidth()) {
                        Column(
                            modifier = Modifier.padding(12.dp),
                            verticalArrangement = Arrangement.spacedBy(4.dp)
                        ) {
                            val envLabel = when {
                                q.isMock -> "Báo giá giả lập (${q.provider} - ${q.environment ?: "MOCK"})"
                                q.environment == "AHAMOVE_STAGING" -> "Báo giá AhaMove Staging (${q.serviceId ?: "BIKE"})"
                                else -> "${q.provider}${q.environment?.let { " ($it)" } ?: ""}"
                            }
                            Text(envLabel, fontWeight = FontWeight.SemiBold)
                            Text("Phí vận chuyển: ${formatVnd(q.fee)}")
                            q.distanceKm?.let { dist ->
                                Text("Khoảng cách ước tính: $dist km")
                            }
                            q.durationSeconds?.let { sec ->
                                val mins = ((sec + 59) / 60).coerceAtLeast(1)
                                Text("Thời gian giao dự kiến: ~$mins phút")
                            }
                            remainingSeconds?.let { secs ->
                                Text("Hiệu lực báo giá còn: ${secs}s")
                            }
                            when (q.addressVerificationStatus) {
                                "ADDRESS_ONLY_UNVERIFIED" -> Text(
                                    "Địa chỉ chưa được xác minh vị trí. Vui lòng kiểm tra thông tin giao hàng.",
                                    color = MaterialTheme.colorScheme.error,
                                    style = MaterialTheme.typography.bodySmall
                                )
                                "COORDINATES_PROVIDED" -> Text(
                                    "Tọa độ giao hàng đã được cung cấp (chưa xác minh vị trí).",
                                    style = MaterialTheme.typography.bodySmall
                                )
                            }
                        }
                    }
                }
            }

            HorizontalDivider()

            Text(
                "Phương thức thanh toán",
                fontWeight = FontWeight.Bold
            )

            listOf(
                "COD" to "Thanh toán khi nhận (COD)",
                "MOCK_PREPAID" to "Trả trước (mô phỏng - không giao dịch thật)"
            ).forEach { (id, label) ->
                Row {
                    RadioButton(
                        selected = paymentMethod == id,
                        onClick = { paymentMethod = id }
                    )
                    Text(
                        label,
                        modifier = Modifier.padding(top = 12.dp)
                    )
                }
            }

            HorizontalDivider()

            Text(
                "Voucher",
                fontWeight = FontWeight.Bold
            )

            OutlinedTextField(
                value = voucherInput,
                onValueChange = { voucherInput = it },
                label = { Text("Nhập mã voucher") },
                modifier = Modifier.fillMaxWidth()
            )

            Button(
                onClick = {
                    val code = voucherInput.trim().uppercase()
                    val voucher = vouchers.find {
                        it.code == code
                    }

                    if (voucher == null) {
                        appliedCode = ""
                        message = "Voucher không tồn tại"
                    } else {
                        appliedCode = code
                        message =
                            "Đã chọn $code. Server sẽ xác thực " +
                                "khi đặt hàng."
                    }
                }
            ) {
                Text("Áp dụng")
            }

            if (appliedCode.isNotBlank()) {
                TextButton(
                    onClick = {
                        appliedCode = ""
                        voucherInput = ""
                    }
                ) {
                    Text("Bỏ voucher")
                }
            }

            Text("Mã thử: WELCOME10, SAVE20K")

            HorizontalDivider()

            if (validQuote != null) {
                Text(
                    "Chi tiết thanh toán (Backend xác nhận)",
                    fontWeight = FontWeight.Bold
                )
                Text("Tiền hàng: ${formatVnd(validQuote.subtotal ?: localGoodsSubtotal)}")
                Text("Giảm giá: -${formatVnd(validQuote.discount ?: 0)}")
                validQuote.netGoodsValue?.let { netGoods ->
                    Text("Tiền hàng sau giảm: ${formatVnd(netGoods)}")
                }
                Text("Phí ship: ${formatVnd(validQuote.fee)}")
                Text(
                    "Tổng thanh toán: ${formatVnd(validQuote.total ?: validQuote.fee)}",
                    fontWeight = FontWeight.Bold
                )
                if (paymentMethod == "COD" && validQuote.codAmount != null) {
                    Text(
                        "COD thu hộ tiền hàng: ${formatVnd(validQuote.codAmount)} (phí ship thu riêng theo ${validQuote.providerPaymentMethod ?: "COD"})",
                        style = MaterialTheme.typography.bodySmall
                    )
                }
            } else {
                Text(
                    "Chi tiết thanh toán (dự kiến)",
                    fontWeight = FontWeight.Bold
                )
                Text("Tiền hàng dự kiến (chưa gồm phí ship): ${formatVnd(localGoodsSubtotal)}")
                Text("Phí ship: Chưa có báo giá hợp lệ")
                Text(
                    "Tổng thanh toán: Vui lòng tính phí giao hàng để chốt giá",
                    fontWeight = FontWeight.Bold
                )
            }

            Text(
                "Tổng chính thức do FastAPI tính. " +
                    "Voucher không giảm phí vận chuyển.",
                style = MaterialTheme.typography.bodySmall
            )

            if (message.isNotBlank()) {
                Text(
                    message,
                    color = MaterialTheme.colorScheme.primary
                )
            }

            Spacer(Modifier.height(24.dp))
        }
    }
}
