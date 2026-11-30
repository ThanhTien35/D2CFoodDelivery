package com.example.d2cfooddelivery.viewmodel

import android.app.Application
import androidx.lifecycle.AndroidViewModel
import com.example.d2cfooddelivery.data.CartRepository
import com.example.d2cfooddelivery.model.CartItem
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow

class CartViewModel(application: Application) :
    AndroidViewModel(application) {

    private val repository = CartRepository(application)

    private val _cartItems = MutableStateFlow(
        repository.loadCart()
    )

    val cartItems = _cartItems.asStateFlow()

    val totalQuantity: Int
        get() = _cartItems.value.sumOf { it.quantity }

    val subtotal: Int
        get() = _cartItems.value.sumOf { it.totalPrice }

    fun addToCart(newItem: CartItem) {
        if (newItem.quantity <= 0) return

        updateCart { current ->
            val existingIndex = current.indexOfFirst {
                it.hasSameConfiguration(newItem)
            }

            if (existingIndex >= 0) {
                current.mapIndexed { index, item ->
                    if (index == existingIndex) {
                        item.copy(
                            quantity = item.quantity +
                                    newItem.quantity
                        )
                    } else {
                        item
                    }
                }
            } else {
                current + newItem
            }
        }
    }

    fun increaseQuantity(cartItemId: String) {
        updateCart { current ->
            current.map { item ->
                if (item.cartItemId == cartItemId) {
                    item.copy(quantity = item.quantity + 1)
                } else {
                    item
                }
            }
        }
    }

    fun decreaseQuantity(cartItemId: String) {
        updateCart { current ->
            current.map { item ->
                if (item.cartItemId == cartItemId &&
                    item.quantity > 1
                ) {
                    item.copy(quantity = item.quantity - 1)
                } else {
                    item
                }
            }
        }
    }

    fun removeItem(cartItemId: String) {
        updateCart { current ->
            current.filterNot {
                it.cartItemId == cartItemId
            }
        }
    }

    fun clearCart() {
        updateCart { emptyList() }
    }

    private fun updateCart(
        transform: (List<CartItem>) -> List<CartItem>
    ) {
        val updated = transform(_cartItems.value)
        _cartItems.value = updated
        repository.saveCart(updated)
    }
}
