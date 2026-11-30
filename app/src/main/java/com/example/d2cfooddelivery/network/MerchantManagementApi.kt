package com.example.d2cfooddelivery.network

import retrofit2.http.*

data class FoodWriteDto(val name: String, val category: String, val emoji: String = "🍽️", val base_price: Int, val available: Boolean = true)
data class AvailabilityDto(val available: Boolean)
data class SizeWriteDto(val name: String, val extra_price: Int)
data class ToppingWriteDto(val name: String, val price: Int)
data class VoucherWriteDto(val code: String, val kind: String, val value: Int, val min_subtotal: Int, val max_discount: Int?, val expires_at: String, val usage_limit: Int)
data class VoucherEditDto(val kind: String, val value: Int, val min_subtotal: Int, val max_discount: Int?, val expires_at: String, val usage_limit: Int)

interface MerchantManagementApi {
    @GET("merchant/foods") suspend fun foods(): List<FoodDto>
    @POST("merchant/foods") suspend fun createFood(@Body body: FoodWriteDto): FoodDto
    @PUT("merchant/foods/{id}") suspend fun editFood(@Path("id") id: Int, @Body body: FoodWriteDto): FoodDto
    @PATCH("merchant/foods/{id}/availability") suspend fun availability(@Path("id") id: Int, @Body body: AvailabilityDto): FoodDto
    @POST("merchant/foods/{id}/sizes") suspend fun addSize(@Path("id") id: Int, @Body body: SizeWriteDto): SizeDto
    @PUT("merchant/sizes/{id}") suspend fun editSize(@Path("id") id: Int, @Body body: SizeWriteDto): SizeDto
    @DELETE("merchant/sizes/{id}") suspend fun deleteSize(@Path("id") id: Int)
    @POST("merchant/foods/{id}/toppings") suspend fun addTopping(@Path("id") id: Int, @Body body: ToppingWriteDto): ToppingDto
    @PUT("merchant/toppings/{id}") suspend fun editTopping(@Path("id") id: Int, @Body body: ToppingWriteDto): ToppingDto
    @DELETE("merchant/toppings/{id}") suspend fun deleteTopping(@Path("id") id: Int)
    @GET("vouchers") suspend fun vouchers(): List<VoucherDto>
    @POST("merchant/vouchers") suspend fun createVoucher(@Body body: VoucherWriteDto): VoucherDto
    @PUT("merchant/vouchers/{code}") suspend fun editVoucher(@Path("code") code: String, @Body body: VoucherEditDto): VoucherDto
    @PATCH("merchant/vouchers/{code}/disable") suspend fun disableVoucher(@Path("code") code: String): VoucherDto
}
