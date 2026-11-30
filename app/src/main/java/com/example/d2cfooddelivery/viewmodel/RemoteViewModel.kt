package com.example.d2cfooddelivery.viewmodel

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.example.d2cfooddelivery.data.AddressGeocodingRepository
import com.example.d2cfooddelivery.data.AndroidGeocoderBackend
import com.example.d2cfooddelivery.data.DeliveryRepository
import com.example.d2cfooddelivery.data.ShippingRepository
import com.example.d2cfooddelivery.data.toDemoOrder
import com.example.d2cfooddelivery.data.toDomain
import com.example.d2cfooddelivery.data.toFood
import com.example.d2cfooddelivery.model.DeliveryLocation
import com.example.d2cfooddelivery.model.DeliveryShipment
import com.example.d2cfooddelivery.model.DeliveryTracking
import com.example.d2cfooddelivery.model.DemoOrder
import com.example.d2cfooddelivery.model.Food
import com.example.d2cfooddelivery.model.GeocodingCandidate
import com.example.d2cfooddelivery.network.AdvanceDeliveryRequest
import com.example.d2cfooddelivery.network.CreateOrderRequest
import com.example.d2cfooddelivery.network.FoodDeliveryApi
import com.example.d2cfooddelivery.network.OrderDto
import com.example.d2cfooddelivery.network.RetrofitClient
import com.example.d2cfooddelivery.network.ShippingDto
import com.example.d2cfooddelivery.network.StatusUpdateRequest
import com.example.d2cfooddelivery.network.VoucherDto
import com.example.d2cfooddelivery.network.apiErrorMessage
import com.example.d2cfooddelivery.network.parseApiError
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import retrofit2.HttpException
import java.io.IOException

class RemoteViewModel(application: Application) :
    AndroidViewModel(application) {

    companion object {
        const val DEMO_CUSTOMER_ID = "customer-demo"
    }

    private val api: FoodDeliveryApi = RetrofitClient.api

    private val _foods = MutableStateFlow<List<Food>>(emptyList())
    val foods = _foods.asStateFlow()

    private val _orders = MutableStateFlow<List<DemoOrder>>(
        emptyList()
    )
    val orders = _orders.asStateFlow()

    private val _vouchers = MutableStateFlow<List<VoucherDto>>(
        emptyList()
    )
    val vouchers = _vouchers.asStateFlow()

    private val _loading = MutableStateFlow(false)
    val loading = _loading.asStateFlow()

    private val _error = MutableStateFlow("")
    val error = _error.asStateFlow()

    private val _merchantActionError = MutableStateFlow("")
    val merchantActionError = _merchantActionError.asStateFlow()

    private val _busy = MutableStateFlow(false)
    val busy = _busy.asStateFlow()

    private val refundCoordinator = RefundOperationCoordinator()
    private val _refundBusyOrderIds = MutableStateFlow<Set<Int>>(emptySet())
    val refundBusyOrderIds: StateFlow<Set<Int>> = _refundBusyOrderIds.asStateFlow()

    private val quoteCoordinator = CheckoutQuoteCoordinator()
    private val _quoteState = MutableStateFlow<CheckoutQuoteState>(CheckoutQuoteState.Idle)
    val quoteState: StateFlow<CheckoutQuoteState> = _quoteState.asStateFlow()

    private val _orderSubmitting = MutableStateFlow(false)
    val orderSubmitting: StateFlow<Boolean> = _orderSubmitting.asStateFlow()

    private val geocodingRepository = AddressGeocodingRepository(AndroidGeocoderBackend(application))
    private val locationCoordinator = DeliveryLocationCoordinator()
    private val _locationState = MutableStateFlow<DeliveryLocationState>(DeliveryLocationState.Idle)
    val locationState: StateFlow<DeliveryLocationState> = _locationState.asStateFlow()

    private var quoteJob: Job? = null
    private var locationJob: Job? = null
    private var deliveryJob: Job? = null

    private val deliveryCoordinator = DeliveryUiCoordinator()
    private val _deliveryState = MutableStateFlow(DeliveryUiState.empty())
    val deliveryState: StateFlow<DeliveryUiState> = _deliveryState.asStateFlow()

    fun loadFoods() {
        viewModelScope.launch {
            _loading.value = true
            _error.value = ""

            try {
                _foods.value = api.getFoods()
                    .filter { it.available }
                    .map { it.toFood() }
            } catch (e: Exception) {
                _error.value = errorText(e)
            } finally {
                _loading.value = false
            }
        }
    }

    fun loadVouchers() {
        viewModelScope.launch {
            try {
                _vouchers.value = api.getVouchers()
            } catch (e: Exception) {
                _error.value = errorText(e)
            }
        }
    }

    fun loadOrders(customerOnly: Boolean) {
        viewModelScope.launch {
            _loading.value = true
            _error.value = ""

            try {
                val customerId = if (customerOnly) {
                    DEMO_CUSTOMER_ID
                } else {
                    null
                }

                _orders.value = api.getOrders(customerId)
                    .map { it.toDemoOrder() }
            } catch (e: Exception) {
                _error.value = errorText(e)
            } finally {
                _loading.value = false
            }
        }
    }

    /** Legacy zone-based quote method retained only for backward compatibility. */
    suspend fun getShippingQuote(
        zoneId: String
    ): Result<ShippingDto> {
        return try {
            Result.success(api.getShippingQuote(zoneId))
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    fun syncCheckoutSnapshot(snapshot: CheckoutQuoteSnapshot) {
        quoteCoordinator.invalidateForInputChange(snapshot)
        _quoteState.value = quoteCoordinator.state
    }

    fun checkQuoteExpiration() {
        if (quoteCoordinator.checkExpiration()) {
            _quoteState.value = quoteCoordinator.state
        }
    }

    fun onDeliveryAddressChanged(newAddress: String) {
        locationJob?.cancel()
        locationCoordinator.onAddressInputChanged(newAddress)
        _locationState.value = locationCoordinator.state
    }

    fun searchDeliveryLocation(address: String) {
        val cleaned = address.trim()
        if (cleaned.isEmpty()) return
        locationJob?.cancel()
        val requestId = locationCoordinator.beginSearch(cleaned)
        _locationState.value = locationCoordinator.state

        locationJob = viewModelScope.launch {
            val result = geocodingRepository.searchAddress(cleaned)
            locationCoordinator.onSearchResult(requestId, cleaned, result)
            _locationState.value = locationCoordinator.state
        }
    }

    fun selectLocationCandidate(candidate: GeocodingCandidate) {
        locationCoordinator.selectCandidate(candidate)
        _locationState.value = locationCoordinator.state
    }

    fun confirmSelectedLocation(): DeliveryLocation? {
        val confirmed = locationCoordinator.confirmSelectedCandidate()
        _locationState.value = locationCoordinator.state
        return confirmed
    }

    fun confirmAddressOnlyLocation(address: String): DeliveryLocation? {
        val confirmed = locationCoordinator.confirmAddressOnly(address)
        _locationState.value = locationCoordinator.state
        return confirmed
    }

    fun clearDeliveryLocation(currentAddress: String) {
        locationJob?.cancel()
        locationCoordinator.clearConfirmedLocation(currentAddress)
        _locationState.value = locationCoordinator.state
    }

    fun requestShippingQuote(snapshot: CheckoutQuoteSnapshot) {
        if (!snapshot.isValidForQuote()) {
            return
        }
        quoteJob?.cancel()
        val requestId = quoteCoordinator.beginQuoteRequest(snapshot)
        val fp = snapshot.fingerprint()
        _quoteState.value = quoteCoordinator.state

        quoteJob = viewModelScope.launch {
            val result = ShippingRepository.fetchShippingQuote(snapshot.toShippingQuoteRequest(), api)
            result
                .onSuccess { quote ->
                    quoteCoordinator.onQuoteSuccess(requestId, fp, quote)
                }
                .onFailure { err ->
                    if (err is CancellationException) throw err
                    quoteCoordinator.onQuoteError(requestId, fp, parseApiError(err))
                }
            _quoteState.value = quoteCoordinator.state
        }
    }

    suspend fun submitCheckoutOrder(
        snapshot: CheckoutQuoteSnapshot,
        storeAccepting: Boolean
    ): Result<OrderDto> {
        val acquired = quoteCoordinator.tryAcquireOrderSubmission(snapshot, storeAccepting)
        if (acquired.isFailure) {
            _quoteState.value = quoteCoordinator.state
            return Result.failure(acquired.exceptionOrNull() ?: IllegalStateException("Không thể đặt hàng"))
        }
        val quote = acquired.getOrThrow()
        _orderSubmitting.value = true
        _busy.value = true

        return try {
            val request = CreateOrderRequest(
                customerId = snapshot.normalizedCustomerId(),
                customerName = snapshot.normalizedCustomerName(),
                phone = snapshot.normalizedPhone(),
                address = snapshot.normalizedAddress(),
                zoneId = null,
                quoteId = quote.quoteId,
                lat = snapshot.lat,
                lng = snapshot.lng,
                paymentMethod = snapshot.paymentMethod,
                voucherCode = snapshot.normalizedVoucherCode(),
                items = snapshot.items
            )
            val order = api.createOrder(request)
            quoteCoordinator.onOrderSuccess()
            _quoteState.value = quoteCoordinator.state
            Result.success(order)
        } catch (e: CancellationException) {
            quoteCoordinator.onOrderFailure(parseApiError(e))
            _quoteState.value = quoteCoordinator.state
            throw e
        } catch (e: IOException) {
            val timeoutErr = parseApiError(e).copy(
                message = "Hết thời gian chờ hoặc mất kết nối. Vui lòng kiểm tra trạng thái đơn hàng trước khi đặt lại."
            )
            quoteCoordinator.onOrderFailure(timeoutErr)
            _quoteState.value = quoteCoordinator.state
            Result.failure(IOException(timeoutErr.message, e))
        } catch (e: Exception) {
            val parsed = parseApiError(e)
            quoteCoordinator.onOrderFailure(parsed)
            _quoteState.value = quoteCoordinator.state
            Result.failure(IllegalStateException(parsed.message, e))
        } finally {
            _orderSubmitting.value = false
            _busy.value = false
        }
    }

    suspend fun placeOrder(
        request: CreateOrderRequest
    ): Result<OrderDto> {
        if (_busy.value) {
            return Result.failure(
                IllegalStateException("Đang xử lý đơn hàng")
            )
        }

        _busy.value = true

        return try {
            val order = api.createOrder(request)
            Result.success(order)
        } catch (e: Exception) {
            Result.failure(e)
        } finally {
            _busy.value = false
        }
    }

    fun updateStatus(
        orderId: String,
        action: String,
        reason: String? = null,
        onSuccess: () -> Unit = {}
    ) {
        val id = orderId.toIntOrNull() ?: run {
            _error.value = "Mã đơn hàng không hợp lệ"
            return
        }

        if (_busy.value) return
        val isRefundAction = action.equals("refund", ignoreCase = true)
        val refundToken = if (isRefundAction) {
            refundCoordinator.tryBegin(id) ?: return
        } else {
            null
        }
        if (refundToken != null) {
            _refundBusyOrderIds.value = refundCoordinator.inFlightOrderIds
        }

        viewModelScope.launch {
            _busy.value = true
            _merchantActionError.value = ""

            try {
                api.updateOrderStatus(
                    id,
                    StatusUpdateRequest(
                        action = action,
                        reason = reason
                    )
                )

                _orders.value = api.getOrders()
                    .map { it.toDemoOrder() }
                onSuccess()
            } catch (e: Exception) {
                val parsed = parseApiError(e)
                _merchantActionError.value = parsed.message
                if (parsed.code == "ORDER_LOCKED_FOR_DELIVERY" ||
                    parsed.code == "CONCURRENT_STATUS_OR_DISPATCH_CONFLICT" ||
                    isRefundAction
                ) {
                    try {
                        _orders.value = api.getOrders().map { it.toDemoOrder() }
                    } catch (_: Exception) {
                        // Keep error message without crashing
                    }
                }
            } finally {
                if (refundToken != null) {
                    refundCoordinator.finish(id, refundToken)
                    _refundBusyOrderIds.value = refundCoordinator.inFlightOrderIds
                }
                _busy.value = false
            }
        }
    }

    fun reconcileOrderRefund(
        orderId: String,
        onSuccess: () -> Unit = {}
    ) {
        val id = orderId.toIntOrNull() ?: run {
            _merchantActionError.value = "Mã đơn hàng không hợp lệ"
            return
        }
        if (_busy.value) return
        val token = refundCoordinator.tryBegin(id) ?: return
        _refundBusyOrderIds.value = refundCoordinator.inFlightOrderIds

        viewModelScope.launch {
            _busy.value = true
            _merchantActionError.value = ""
            try {
                api.reconcileOrderRefund(id)
                _orders.value = api.getOrders().map { it.toDemoOrder() }
                onSuccess()
            } catch (e: Exception) {
                _merchantActionError.value = parseApiError(e).message
            } finally {
                refundCoordinator.finish(id, token)
                _refundBusyOrderIds.value = refundCoordinator.inFlightOrderIds
                _busy.value = false
            }
        }
    }

    fun initDeliveryForOrder(orderId: Int, order: DemoOrder?) {
        val token = deliveryCoordinator.beginLoadShipment(orderId, order) ?: return
        _deliveryState.value = deliveryCoordinator.state
        deliveryJob?.cancel()
        deliveryJob = viewModelScope.launch {
            val result = DeliveryRepository.getShipment(orderId)
            result
                .onSuccess { shipment ->
                    deliveryCoordinator.onLoadShipmentSuccess(orderId, token, shipment)
                }
                .onFailure { err ->
                    deliveryCoordinator.onLoadShipmentError(
                        orderId,
                        token,
                        DeliveryRepository.classifyDeliveryError(err)
                    )
                }
            _deliveryState.value = deliveryCoordinator.state
        }
    }

    fun callShipper(orderId: Int, deliveryNote: String) {
        val token = deliveryCoordinator.beginCallShipper(orderId) ?: return
        _deliveryState.value = deliveryCoordinator.state
        deliveryJob = viewModelScope.launch {
            try {
                val result = DeliveryRepository.callShipper(orderId, deliveryNote)
                result
                    .onSuccess { shipment ->
                        deliveryCoordinator.onCallShipperSuccess(orderId, token, shipment)
                        try {
                            _orders.value = api.getOrders().map { it.toDemoOrder() }
                        } catch (_: Exception) {
                        }
                    }
                    .onFailure { err ->
                        deliveryCoordinator.onCallShipperError(
                            orderId,
                            token,
                            DeliveryRepository.classifyDeliveryError(err)
                        )
                    }
            } catch (ce: CancellationException) {
                deliveryCoordinator.onCallShipperCancelled(orderId, token)
                _deliveryState.value = deliveryCoordinator.state
                throw ce
            }
            _deliveryState.value = deliveryCoordinator.state
        }
    }

    fun reconcileShipment(orderId: Int) {
        val token = deliveryCoordinator.beginReconcile(orderId) ?: return
        _deliveryState.value = deliveryCoordinator.state
        deliveryJob = viewModelScope.launch {
            val result = DeliveryRepository.reconcileShipment(orderId)
            result
                .onSuccess { recon ->
                    deliveryCoordinator.onReconcileSuccess(orderId, token, recon)
                    if (recon.reconciled && recon.shipment != null) {
                        try {
                            _orders.value = api.getOrders().map { it.toDemoOrder() }
                        } catch (_: Exception) {
                        }
                    }
                }
                .onFailure { err ->
                    deliveryCoordinator.onReconcileError(
                        orderId,
                        token,
                        DeliveryRepository.classifyDeliveryError(err)
                    )
                }
            _deliveryState.value = deliveryCoordinator.state
        }
    }

    suspend fun advanceMockDriver(
        orderId: Int,
        action: String,
        order: DemoOrder?,
        shipment: DeliveryShipment?,
        tracking: DeliveryTracking?
    ): Result<DeliveryTracking> {
        if (!isMockDriverAllowed(order, shipment, tracking)) {
            return Result.failure(
                IllegalStateException("Không được phép giả lập tài xế cho đơn đối tác hoặc không rõ nguồn gốc")
            )
        }
        return try {
            val dto = RetrofitClient.trackingApi.advance(orderId, AdvanceDeliveryRequest(action))
            Result.success(dto.toDomain())
        } catch (ce: CancellationException) {
            throw ce
        } catch (e: Exception) {
            Result.failure(e)
        }
    }

    fun syncShipmentWithAhaMove(orderId: Int) {
        val token = deliveryCoordinator.beginSyncShipment(orderId) ?: return
        _deliveryState.value = deliveryCoordinator.state
        deliveryJob = viewModelScope.launch {
            val result = DeliveryRepository.syncShipment(orderId)
            result
                .onSuccess { syncRes ->
                    deliveryCoordinator.onSyncShipmentSuccess(orderId, token, syncRes)
                    try {
                        _orders.value = api.getOrders().map { it.toDemoOrder() }
                    } catch (_: Exception) {
                    }
                }
                .onFailure { err ->
                    deliveryCoordinator.onSyncShipmentError(
                        orderId,
                        token,
                        DeliveryRepository.classifyDeliveryError(err)
                    )
                }
            _deliveryState.value = deliveryCoordinator.state
        }
    }

    fun clearSessionOrders() {
        deliveryJob?.cancel()
        refundCoordinator.resetSession()
        _refundBusyOrderIds.value = emptySet()
        _orders.value = emptyList()
        _error.value = ""
        _merchantActionError.value = ""
        deliveryCoordinator.selectOrder(-1, null)
        _deliveryState.value = deliveryCoordinator.state
    }
}

fun errorText(e: Throwable): String = apiErrorMessage(e)
