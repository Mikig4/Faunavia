package it.faunavia.app

import android.graphics.BitmapFactory
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class DigiscopingEyeQualityDeviceTest {
    @Test fun distinguishesTheNativeKingfisherEyeFromTheSameEyeOutOfFocus() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val source = BitmapFactory.decodeResource(context.resources, R.drawable.river_cover)
        val size = 96
        var luma = IntArray(size * size)
        // The glint on the project-owned cover is at (1641, 238) in the original 2172 x 724 image.
        source.getPixels(luma, 0, size, 1641 - size / 2, 238 - size / 2, size, size)
        source.recycle()
        for (i in luma.indices) {
            val pixel = luma[i]
            luma[i] = (77 * (pixel shr 16 and 255) + 150 * (pixel shr 8 and 255) + 29 * (pixel and 255)) shr 8
        }
        fun quality() = eyeSharpness(luma, size, size, 48f, 48f, 18f)
        val original = quality()
        // Eight separable binomial passes approximate two native pixels of Gaussian blur.
        repeat(8) {
            for (step in listOf(1, size)) {
                luma = IntArray(luma.size) { i ->
                    if (i < step || i >= luma.size - step) luma[i] else
                        (luma[i - step] + 2 * luma[i] + luma[i + step] + 2) / 4
                }
            }
        }
        val blurred = quality()
        assertTrue("Source score $original", original >= EyeClarity.MIN_QUALITY)
        assertTrue("Defocused score $blurred", blurred < EyeClarity.MIN_QUALITY)
        assertTrue("Source $original, defocused $blurred", original > blurred + .25f)
    }
}
