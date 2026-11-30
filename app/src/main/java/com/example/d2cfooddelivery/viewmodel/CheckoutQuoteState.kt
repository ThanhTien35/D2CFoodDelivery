package com.example.d2cfooddelivery.viewmodel

import com.example.d2cfooddelivery.model.CartItem
import com.example.d2cfooddelivery.model.ShippingQuote
import com.example.d2cfooddelivery.model.isValidCoordinatePair
import com.example.d2cfooddelivery.network.OrderItemRequest
import com.example.d2cfooddelivery.network.ParsedApiError
import com.example.d2cfooddelivery.network.ShippingQuoteRequest

private val PHONE_REGEX = Regex("^(0[0-9]{9}|84[0-9]{9})$")

/**
 * Immutable snapshot of all Checkout fields bound to a Backend shipping quote.
 */
data class CheckoutQuoteSnapshot(
    val customerId: String,
    val customerName: String,
    val phone: String,
    val address: String,
    val lat: Double? = null,
    val lng: Double? = null,
    val paymentMethod: String,
    val voucherCode: String? = null,
    val items: List<OrderItemRequest>
) {
    fun normalizedCustomerId(): String = customerId.trim()
    fun normalizedCustomerName(): String = customerName.trim()
    fun normalizedPhone(): String = phone.trim()
    fun normalizedAddress(): String = address.trim()
    fun normalizedVoucherCode(): String? = voucherCode?.trim()?.uppercase()?.takeIf { it.isNotEmpty() }

    fun isValidForQuote(): Boolean {
        if (items.isEmpty()) return false
        if (normalizedCustomerId().isEmpty()) return false
        if (normalizedCustomerName().isEmpty()) return false
        if (!PHONE_REGEX.matches(normalizedPhone())) return false
        if (normalizedAddress().isEmpty()) return false
        if (paymentMethod != "COD" && paymentMethod != "MOCK_PREPAID") return false
        if ((lat == null) != (lng == null)) return false
        if (lat != null && lng != null && !isValidCoordinatePair(lat, lng)) return false
        return true
    }

    fun fingerprint(): String {
        val itemsPart = items.joinToString(separator = ";") { item ->
            val toppings = item.toppingIds.sorted().joinToString(",")
            "${item.foodId}:${item.sizeId}:[$toppings]:${item.note.trim()}:${item.quantity}"
        }
        return listOf(
            normalizedCustomerId(),
            normalizedCustomerName(),
            normalizedPhone(),
            normalizedAddress(),
            lat?.toString() ?: "null",
            lng?.toString() ?: "null",
            paymentMethod,
            normalizedVoucherCode() ?: "null",
            itemsPart
        ).joinToString(separator = "|")
    }

    fun toShippingQuoteRequest(): ShippingQuoteRequest = ShippingQuoteRequest(
        customerId = normalizedCustomerId(),
        customerName = normalizedCustomerName(),
        phone = normalizedPhone(),
        address = normalizedAddress(),
        lat = lat,
        lng = lng,
        paymentMethod = paymentMethod,
        items = items,
        voucherCode = normalizedVoucherCode(),
        zoneId = null
    )

    companion object {
        fun fromCart(
            customerId: String,
            customerName: String,
            phone: String,
            address: String,
            lat: Double? = null,
            lng: Double? = null,
            paymentMethod: String,
            voucherCode: String?,
            cartItems: List<CartItem>
        ): CheckoutQuoteSnapshot {
            val mappedItems = cartItems.map { item ->
                OrderItemRequest(
                    foodId = item.foodId,
                    sizeId = item.sizeId,
                    toppingIds = item.toppings.map { it.id },
                    note = item.note.trim(),
                    quantity = item.quantity
                )
            }
            return CheckoutQuoteSnapshot(
                customerId = customerId,
                customerName = customerName,
                phone = phone,
                address = address,
                lat = lat,
                lng = lng,
                paymentMethod = paymentMethod,
                voucherCode = voucherCode,
                items = mappedItems
            )
        }
    }
}

sealed interface CheckoutQuoteState {
    data object Idle : CheckoutQuoteState

    data class Loading(
        val requestId: Long,
        val requestFingerprint: String
    ) : CheckoutQuoteState

    data class Success(
        val quote: ShippingQuote,
        val requestFingerprint: String,
        val requestId: Long
    ) : CheckoutQuoteState

    data class Error(
        val message: String,
        val code: String? = null,
        val httpStatus: Int? = null,
        val requestFingerprint: String,
        val requestId: Long
    ) : CheckoutQuoteState

    data class StaleOrExpired(
        val reason: String,
        val isExpired: Boolean,
        val previousQuote: ShippingQuote? = null
    ) : CheckoutQuoteState
}

/**
 * Pure-Kotlin state coordinator for shipping quote lifecycle, stale-response protection,
 * expiration checks, input invalidation, and duplicate order submission prevention.
 */
class CheckoutQuoteCoordinator(
    private val clock: () -> Long = { System.currentTimeMillis() }
) {
    private var currentGenerationId: Long = 0L
    private var activeFingerprint: String? = null
    private var _state: CheckoutQuoteState = CheckoutQuoteState.Idle
    private var _isSubmittingOrder: Boolean = false

    val state: CheckoutQuoteState
        get() = _state

    val isSubmittingOrder: Boolean
        get() = _isSubmittingOrder

    @Synchronized
    fun beginQuoteRequest(snapshot: CheckoutQuoteSnapshot): Long {
        require(snapshot.isValidForQuote()) {
            "Thông tin giao hàng hoặc giỏ hàng chưa hợp lệ để báo giá"
        }
        val fp = snapshot.fingerprint()
        currentGenerationId += 1L
        activeFingerprint = fp
        _state = CheckoutQuoteState.Loading(
            requestId = currentGenerationId,
            requestFingerprint = fp
        )
        return currentGenerationId
    }

    @Synchronized
    fun onQuoteSuccess(
        requestId: Long,
        requestFingerprint: String,
        quote: ShippingQuote
    ) {
        if (requestId != currentGenerationId || requestFingerprint != activeFingerprint) {
            return
        }
        if (quote.isExpired(clock())) {
            _state = CheckoutQuoteState.StaleOrExpired(
                reason = "Báo giá vận chuyển đã hết hạn. Vui lòng báo giá lại.",
                isExpired = true,
                previousQuote = quote
            )
            return
        }
        _state = CheckoutQuoteState.Success(
            quote = quote,
            requestFingerprint = requestFingerprint,
            requestId = requestId
        )
    }

    @Synchronized
    fun onQuoteError(
        requestId: Long,
        requestFingerprint: String,
        error: ParsedApiError
    ) {
        if (requestId != currentGenerationId || requestFingerprint != activeFingerprint) {
            return
        }
        _state = CheckoutQuoteState.Error(
            message = error.message,
            code = error.code,
            httpStatus = error.httpStatus,
            requestFingerprint = requestFingerprint,
            requestId = requestId
        )
    }

    @Synchronized
    fun invalidateForInputChange(newSnapshot: CheckoutQuoteSnapshot) {
        val newFp = newSnapshot.fingerprint()
        if (newFp == activeFingerprint) {
            checkExpiration()
            return
        }
        currentGenerationId += 1L
        activeFingerprint = newFp
        val current = _state
        _state = when (current) {
            is CheckoutQuoteState.Success -> CheckoutQuoteState.StaleOrExpired(
                reason = "Thông tin đặt hàng đã thay đổi. Vui lòng cập nhật báo giá.",
                isExpired = false,
                previousQuote = current.quote
            )
            is CheckoutQuoteState.Idle -> CheckoutQuoteState.Idle
            else -> CheckoutQuoteState.Idle
        }
    }

    @Synchronized
    fun checkExpiration(): Boolean {
        val current = _state
        if (current is CheckoutQuoteState.Success && current.quote.isExpired(clock())) {
            _state = CheckoutQuoteState.StaleOrExpired(
                reason = "Báo giá vận chuyển đã hết hạn. Vui lòng báo giá lại.",
                isExpired = true,
                previousQuote = current.quote
            )
            return true
        }
        return false
    }

    @Synchronized
    fun canSubmitOrder(
        snapshot: CheckoutQuoteSnapshot,
        storeAccepting: Boolean
    ): Boolean {
        if (_isSubmittingOrder || !storeAccepting) return false
        if (!snapshot.isValidForQuote()) return false
        val current = _state as? CheckoutQuoteState.Success ?: return false
        if (current.requestFingerprint != snapshot.fingerprint()) return false
        if (current.quote.quoteId.isBlank()) return false
        if (current.quote.isExpired(clock())) return false
        return true
    }

    @Synchronized
    fun tryAcquireOrderSubmission(
        snapshot: CheckoutQuoteSnapshot,
        storeAccepting: Boolean
    ): Result<ShippingQuote> {
        if (_isSubmittingOrder) {
            return Result.failure(IllegalStateException("Đơn hàng đang được xử lý, vui lòng không nhấn lại."))
        }
        if (!storeAccepting) {
            return Result.failure(IllegalStateException("Cửa hàng hiện không nhận đơn."))
        }
        if (!snapshot.isValidForQuote()) {
            return Result.failure(IllegalStateException("Thông tin giao hàng hoặc giỏ hàng chưa hợp lệ."))
        }
        val current = _state as? CheckoutQuoteState.Success
            ?: return Result.failure(IllegalStateException("Vui lòng tính phí vận chuyển trước khi đặt hàng."))
        if (current.requestFingerprint != snapshot.fingerprint()) {
            invalidateForInputChange(snapshot)
            return Result.failure(IllegalStateException("Thông tin đặt hàng đã thay đổi. Vui lòng cập nhật báo giá."))
        }
        if (current.quote.quoteId.isBlank()) {
            return Result.failure(IllegalStateException("Mã báo giá không hợp lệ. Vui lòng báo giá lại."))
        }
        if (current.quote.isExpired(clock())) {
            checkExpiration()
            return Result.failure(IllegalStateException("Báo giá vận chuyển đã hết hạn. Vui lòng báo giá lại."))
        }
        _isSubmittingOrder = true
        return Result.success(current.quote)
    }

    @Synchronized
    fun onOrderSuccess() {
        _isSubmittingOrder = false
        currentGenerationId += 1L
        activeFingerprint = null
        _state = CheckoutQuoteState.Idle
    }

    @Synchronized
    fun onOrderFailure(error: ParsedApiError) {
        _isSubmittingOrder = false
        when (error.code) {
            "QUOTE_PRICE_CHANGED", "QUOTE_MISMATCH", "QUOTE_EXPIRED", "QUOTE_NOT_FOUND" -> {
                val prev = (_state as? CheckoutQuoteState.Success)?.quote
                currentGenerationId += 1L
                _state = CheckoutQuoteState.StaleOrExpired(
                    reason = error.message,
                    isExpired = error.code == "QUOTE_EXPIRED",
                    previousQuote = prev
                )
            }
            "QUOTE_ALREADY_USED" -> {
                currentGenerationId += 1L
                _state = CheckoutQuoteState.Error(
                    message = error.message,
                    code = error.code,
                    httpStatus = error.httpStatus,
                    requestFingerprint = activeFingerprint.orEmpty(),
                    requestId = currentGenerationId
                )
            }
        }
    }
}
