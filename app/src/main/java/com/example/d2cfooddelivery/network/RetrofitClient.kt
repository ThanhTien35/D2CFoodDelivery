package com.example.d2cfooddelivery.network

import okhttp3.OkHttpClient
import okhttp3.logging.HttpLoggingInterceptor
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import java.util.concurrent.TimeUnit

object RetrofitClient {

    // 10.0.2.2 là địa chỉ trỏ về localhost máy host từ Android Emulator
    private const val BASE_URL = "http://10.0.2.2:8000/"

    private val logging = HttpLoggingInterceptor().apply {
        level = HttpLoggingInterceptor.Level.BODY
    }

    internal fun buildHttpClient(): OkHttpClient = OkHttpClient.Builder()
        .addInterceptor(logging)
        .retryOnConnectionFailure(false)
        .connectTimeout(60, TimeUnit.SECONDS)
        .readTimeout(60, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS)
        .build()

    private val client: OkHttpClient by lazy { buildHttpClient() }

    private val retrofit: Retrofit by lazy {
        Retrofit.Builder()
            .baseUrl(BASE_URL)
            .client(client)
            .addConverterFactory(GsonConverterFactory.create())
            .build()
    }

    val api: FoodDeliveryApi by lazy {
        retrofit.create(FoodDeliveryApi::class.java)
    }

    val managementApi: MerchantManagementApi by lazy {
        retrofit.create(MerchantManagementApi::class.java)
    }

    val storeApi: StoreApi by lazy {
        retrofit.create(StoreApi::class.java)
    }

    val deliveryApi: DeliveryApi by lazy {
        retrofit.create(DeliveryApi::class.java)
    }

    val trackingApi: TrackingApi by lazy {
        retrofit.create(TrackingApi::class.java)
    }

    val notificationApi: NotificationApi by lazy {
        retrofit.create(NotificationApi::class.java)
    }
}
