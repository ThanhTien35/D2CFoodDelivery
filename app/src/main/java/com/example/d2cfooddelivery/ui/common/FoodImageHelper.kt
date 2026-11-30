package com.example.d2cfooddelivery.ui.common

import androidx.annotation.DrawableRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import com.example.d2cfooddelivery.R

object FoodImageHelper {

    @DrawableRes
    fun getDrawableForFood(foodId: Int? = null, foodName: String? = null): Int {
        // 1. Ánh xạ ưu tiên theo ID đã xác minh
        if (foodId != null && foodId > 0) {
            when (foodId) {
                1 -> return R.drawable.food_bun_bo_hue
                2 -> return R.drawable.food_com_ga
                3 -> return R.drawable.food_tra_dao
                4 -> return R.drawable.food_pho_bo
                5 -> return R.drawable.food_bun_rieu
                6 -> return R.drawable.food_hu_tieu
                7 -> return R.drawable.food_com_tam
                8 -> return R.drawable.food_com_chien
                9 -> return R.drawable.food_tra_tac
                10 -> return R.drawable.food_bac_xiu
            }
        }

        // 2. Ánh xạ dự phòng theo tên món ăn (chuẩn hóa không phân biệt hoa thường)
        if (!foodName.isNullOrBlank()) {
            val normalized = foodName.trim().lowercase()
            return when {
                normalized.contains("bún bò") || normalized.contains("bun bo") -> R.drawable.food_bun_bo_hue
                normalized.contains("cơm gà") || normalized.contains("com ga") -> R.drawable.food_com_ga
                normalized.contains("trà đào") || normalized.contains("tra dao") -> R.drawable.food_tra_dao
                normalized.contains("phở bò") || normalized.contains("pho bo") || normalized.contains("phở") -> R.drawable.food_pho_bo
                normalized.contains("bún riêu") || normalized.contains("bun rieu") -> R.drawable.food_bun_rieu
                normalized.contains("hủ tiếu") || normalized.contains("hu tieu") -> R.drawable.food_hu_tieu
                normalized.contains("cơm tấm") || normalized.contains("com tam") -> R.drawable.food_com_tam
                normalized.contains("cơm chiên") || normalized.contains("com chien") -> R.drawable.food_com_chien
                normalized.contains("trà tắc") || normalized.contains("tra tac") -> R.drawable.food_tra_tac
                normalized.contains("bạc xỉu") || normalized.contains("bac xiu") -> R.drawable.food_bac_xiu
                else -> R.drawable.food_default
            }
        }

        // 3. Mặc định nếu không tìm thấy ID và tên món
        return R.drawable.food_default
    }
}

@Composable
fun FoodThumbnail(
    foodId: Int? = null,
    foodName: String? = null,
    contentDescription: String? = null,
    modifier: Modifier = Modifier,
    shape: Shape = RoundedCornerShape(12.dp),
    contentScale: ContentScale = ContentScale.Crop
) {
    val resId = FoodImageHelper.getDrawableForFood(foodId = foodId, foodName = foodName)
    Image(
        painter = painterResource(id = resId),
        contentDescription = contentDescription ?: foodName ?: "Ảnh món ăn",
        modifier = modifier.clip(shape),
        contentScale = contentScale
    )
}
