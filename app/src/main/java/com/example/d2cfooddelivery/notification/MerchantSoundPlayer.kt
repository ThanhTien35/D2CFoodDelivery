package com.example.d2cfooddelivery.notification

import android.media.AudioManager
import android.media.ToneGenerator

class MerchantSoundPlayer {

    private val toneGenerator = ToneGenerator(
        AudioManager.STREAM_NOTIFICATION,
        80
    )

    fun playNewOrderSound() {
        try {
            toneGenerator.startTone(
                ToneGenerator.TONE_PROP_BEEP2,
                500
            )
        } catch (_: Exception) {
            // Khong lam crash app neu am thanh bi loi.
        }
    }

    fun release() {
        try {
            toneGenerator.release()
        } catch (_: Exception) {
            // Bo qua loi giai phong tai nguyen.
        }
    }
}
