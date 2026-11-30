package com.example.d2cfooddelivery

import com.example.d2cfooddelivery.data.ShippingRepository
import com.example.d2cfooddelivery.network.CreateOrderRequest
import com.example.d2cfooddelivery.network.FoodDeliveryApi
import com.example.d2cfooddelivery.network.OrderItemRequest
import com.example.d2cfooddelivery.network.ShippingQuoteRequest
import com.google.gson.Gson
import com.google.gson.JsonParser
import kotlinx.coroutines.runBlocking
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Protocol
import okhttp3.Response
import okhttp3.ResponseBody.Companion.toResponseBody
import okio.Buffer
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.POST

class ShippingApiContractTest {

    private fun buildRecordingApi(
        responseCode: Int = 200,
        responseJson: String = "{}",
        recordedPaths: MutableList<String>,
        recordedBodies: MutableList<String>
    ): FoodDeliveryApi {
        val interceptor = Interceptor { chain ->
            val req = chain.request()
            recordedPaths.add("${req.method} ${req.url.encodedPath}")
            val buf = Buffer()
            req.body?.writeTo(buf)
            recordedBodies.add(buf.readUtf8())

            Response.Builder()
                .request(req)
                .protocol(Protocol.HTTP_1_1)
                .code(responseCode)
                .message("OK")
                .body(responseJson.toResponseBody("application/json".toMediaType()))
                .build()
        }
        val client = OkHttpClient.Builder().addInterceptor(interceptor).build()
        return Retrofit.Builder()
            .baseUrl("http://localhost/")
            .client(client)
            .addConverterFactory(GsonConverterFactory.create())
            .build()
            .create(FoodDeliveryApi::class.java)
    }

    @Test
    fun createShippingQuote_hasPostAnnotation_andSerializesExactSnakeCaseContract() = runBlocking {
        val method = FoodDeliveryApi::class.java.methods.first { it.name == "createShippingQuote" }
        val postAnn = method.getAnnotation(POST::class.java)
        assertNotNull(postAnn)
        assertEquals("shipping/quote", postAnn!!.value)

        val paths = mutableListOf<String>()
        val bodies = mutableListOf<String>()
        val sampleResponse = """
            {
              "quote_id": "q_test_123",
              "provider": "AhaMove",
              "environment": "AHAMOVE_STAGING",
              "is_mock": false,
              "service_id": "SGN-BIKE",
              "subtotal": 140000,
              "discount": 14000,
              "net_goods_value": 126000,
              "shipping_fee": 20000,
              "total": 146000,
              "cod_amount": 126000,
              "provider_payment_method": "CASH_BY_RECIPIENT",
              "distance_km": 2.49,
              "duration_seconds": 810,
              "total_fee": 20000,
              "total_price": 20000,
              "fee_source_field": "total_fee",
              "quoted_at": "2026-11-26T03:55:16.185475Z",
              "expires_at": "2026-11-26T04:00:16.185475Z",
              "address_verification_status": "ADDRESS_ONLY_UNVERIFIED"
            }
        """.trimIndent()
        val api = buildRecordingApi(200, sampleResponse, paths, bodies)

        val request = ShippingQuoteRequest(
            customerId = "cust-1",
            customerName = "Nguyen Van A",
            phone = "0901234567",
            address = "227 Nguyen Van Cu, Quan 5, TP HCM",
            lat = null,
            lng = null,
            paymentMethod = "COD",
            items = listOf(
                OrderItemRequest(
                    foodId = 1,
                    sizeId = 2,
                    toppingIds = listOf(1, 3),
                    note = "It cay",
                    quantity = 2
                )
            ),
            voucherCode = "WELCOME10"
        )

        val result = ShippingRepository.fetchShippingQuote(request, api)
        assertTrue(result.isSuccess)
        assertEquals(listOf("POST /shipping/quote"), paths)

        val jsonObj = JsonParser.parseString(bodies.single()).asJsonObject
        assertEquals("cust-1", jsonObj.get("customer_id").asString)
        assertEquals("Nguyen Van A", jsonObj.get("customer_name").asString)
        assertEquals("0901234567", jsonObj.get("phone").asString)
        assertEquals("227 Nguyen Van Cu, Quan 5, TP HCM", jsonObj.get("address").asString)
        assertEquals("COD", jsonObj.get("payment_method").asString)
        assertEquals("WELCOME10", jsonObj.get("voucher_code").asString)
        assertFalse(jsonObj.has("lat"))
        assertFalse(jsonObj.has("lng"))
        assertFalse(jsonObj.has("zone_id"))

        // Must NOT send client-controlled pricing/provider fields
        val forbidden = listOf(
            "shipping_fee", "total", "subtotal", "discount",
            "cod_amount", "item_value", "provider_payment_method",
            "pickup_address", "provider_mode", "quote_fingerprint"
        )
        forbidden.forEach { key ->
            assertFalse("Unexpected field $key", jsonObj.has(key))
        }

        val itemObj = jsonObj.getAsJsonArray("items").get(0).asJsonObject
        assertEquals(1, itemObj.get("food_id").asInt)
        assertEquals(2, itemObj.get("size_id").asInt)
        assertEquals(2, itemObj.getAsJsonArray("topping_ids").size())
        assertEquals("It cay", itemObj.get("note").asString)
        assertEquals(2, itemObj.get("quantity").asInt)
    }

    @Test(expected = IllegalArgumentException::class)
    fun shippingQuoteRequest_rejectsSingleCoordinate() {
        ShippingQuoteRequest(
            customerId = "c1",
            customerName = "A",
            phone = "0901234567",
            address = "Addr",
            lat = 10.76,
            lng = null
        )
    }

    @Test(expected = IllegalArgumentException::class)
    fun shippingQuoteRequest_rejectsZeroZeroCoordinates() {
        ShippingQuoteRequest(
            customerId = "c1",
            customerName = "A",
            phone = "0901234567",
            address = "Addr",
            lat = 0.0,
            lng = 0.0
        )
    }

    @Test
    fun createOrderRequest_serializesQuoteIdWithoutZoneOrClientFees() {
        val req = CreateOrderRequest(
            customerId = "cust-1",
            customerName = "Nguyen Van A",
            phone = "0901234567",
            address = "227 Nguyen Van Cu",
            zoneId = null,
            quoteId = "q_real_999",
            lat = 10.7629,
            lng = 106.6822,
            paymentMethod = "COD",
            voucherCode = null,
            items = listOf(OrderItemRequest(1, 1, emptyList(), "", 1))
        )
        val jsonObj = JsonParser.parseString(Gson().toJson(req)).asJsonObject
        assertEquals("q_real_999", jsonObj.get("quote_id").asString)
        assertEquals(10.7629, jsonObj.get("lat").asDouble, 0.0001)
        assertEquals(106.6822, jsonObj.get("lng").asDouble, 0.0001)
        assertNull(jsonObj.get("zone_id"))
        assertFalse(jsonObj.has("shipping_fee"))
        assertFalse(jsonObj.has("total"))
        assertFalse(jsonObj.has("cod_amount"))
    }

    @Test
    fun fetchShippingQuote_doesNotFallbackOnHttpError() = runBlocking {
        val paths = mutableListOf<String>()
        val bodies = mutableListOf<String>()
        val api = buildRecordingApi(
            504,
            """{"detail":{"code":"PROVIDER_TIMEOUT","message":"Timeout"}}""",
            paths,
            bodies
        )
        val request = ShippingQuoteRequest(
            customerId = "c1",
            customerName = "A",
            phone = "0901234567",
            address = "Addr",
            items = listOf(OrderItemRequest(1, 1, emptyList(), "", 1))
        )
        val result = ShippingRepository.fetchShippingQuote(request, api)
        assertTrue(result.isFailure)
        assertEquals(listOf("POST /shipping/quote"), paths)
    }
}
