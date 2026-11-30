package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.network.RetrofitClient
import org.junit.Assert.assertFalse
import org.junit.Test

class DeliveryTransportPolicyTest {

    @Test
    fun `shared OkHttpClient disables automatic connection-failure retries`() {
        val client = RetrofitClient.buildHttpClient()
        assertFalse(client.retryOnConnectionFailure)
    }
}
