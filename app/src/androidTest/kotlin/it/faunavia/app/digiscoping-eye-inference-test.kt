package it.faunavia.app

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.SystemClock
import android.util.Log
import androidx.core.graphics.scale
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class DigiscopingEyeInferenceTest {
    @Test fun packagedDetectorFindsTheKingfisherEyeAndRejectsAnEmptyField() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val w = 144
        val h = 113
        // Known kingfisher from the existing project-owned river cover, framed like a binocular view.
        val source = BitmapFactory.decodeResource(context.resources, R.drawable.river_cover)
        val crop = Bitmap.createBitmap(source, 1160, 0, 920, 724)
        val scaled = crop.scale(w, h)
        val luma = IntArray(w * h)
        scaled.getPixels(luma, 0, w, 0, 0, w, h)
        scaled.recycle()
        crop.recycle()
        source.recycle()
        for (i in luma.indices) {
            val p = luma[i]
            luma[i] = (77 * (p shr 16 and 255) + 150 * (p shr 8 and 255) + 29 * (p and 255)) shr 8
        }
        val start = SystemClock.elapsedRealtime()
        OnDeviceBirdEyes(context.assets).use { detector ->
            val init = SystemClock.elapsedRealtime() - start
            val point = requireNotNull(detector.detect(luma, w, h, frameCenter, 0))
            assertEquals(.53f, point.x, .04f)
            assertEquals(.33f, point.y, .04f)
            val target = requireNotNull(DigiscopingSubject.selectEye(luma, w, h, point, 100))
            val tracker = DigiscopingAutoTarget()
            tracker.propose(EyeProposal(target, 100, 0))
            fun frame(at: Long) = tracker.update(luma, w, h, frameCenter, null, at, 33, continuous = true, turning = false)
            assertNull(frame(133)?.shift)
            assertTrue(frame(166)?.eye == true)
            val times = LongArray(5) {
                val at = SystemClock.elapsedRealtime()
                assertNotNull(detector.detect(luma, w, h, frameCenter, 0))
                SystemClock.elapsedRealtime() - at
            }
            Log.i("FaunaviaEyeTest", "initMs=$init medianMs=${times.sorted()[2]} point=$point")
            assertNull(detector.detect(IntArray(w * h) { 96 }, w, h, frameCenter, 0))

            // A landscape phone has a rotated camera texture even though the scene is upright.
            val rotated = IntArray(luma.size)
            for (y in 0 until h) for (x in 0 until w) rotated[x * h + (h - 1 - y)] = luma[y * w + x]
            val horizontal = requireNotNull(detector.detect(rotated, h, w, frameCenter, 90))
            assertEquals(1 - point.y, horizontal.x, .01f)
            assertEquals(point.x, horizontal.y, .01f)
        }
    }
}
