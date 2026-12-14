package it.faunavia.app

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Paint
import android.os.SystemClock
import android.util.Log
import androidx.core.graphics.scale
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class DigiscopingAnimalDetectorTest {
    @Test fun packagedModelLocalisesAStillBirdAndIgnoresTheEmptyRiver() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val w = 144
        val h = 113
        val source = BitmapFactory.decodeResource(context.resources, R.drawable.river_cover)
        fun crop(left: Int): Bitmap {
            val region = Bitmap.createBitmap(source, left, 0, 920, 724)
            return region.scale(w, h).also { region.recycle() }
        }
        fun pixels(image: Bitmap) = IntArray(w * h).also { image.getPixels(it, 0, w, 0, 0, w, h) }

        val river = crop(0)
        val bird = crop(1160)
        val full = pixels(bird)
        val empty = pixels(river)
        // Synthetic harder case. Make the same bird smaller, off-centre and partly blended into the river.
        val small = bird.scale(92, 72)
        val mixed = river.copy(Bitmap.Config.ARGB_8888, true)
        Canvas(mixed).drawBitmap(small, 42f, 12f, Paint().apply { alpha = 174 })
        val faint = pixels(mixed)
        val faded = bird.scale(112, 88)
        val hidden = river.copy(Bitmap.Config.ARGB_8888, true)
        Canvas(hidden).drawBitmap(faded, 26f, 8f, Paint().apply { alpha = 72 })
        val lowContrast = pixels(hidden)
        listOf(source, river, bird, small, mixed, faded, hidden).forEach { it.recycle() }

        val start = SystemClock.elapsedRealtime()
        OnDeviceAnimals(context.assets).use { detector ->
            val init = SystemClock.elapsedRealtime() - start
            val main = requireNotNull(detector.detect(full, w, h, 0, true))
            assertTrue(main.bird)
            assertEquals(.56f, main.point.x, .08f)
            assertEquals(.56f, main.point.y, .08f)
            assertTrue(main.width in 0.30f..0.65f)
            assertTrue(main.height in 0.42f..0.78f)
            assertNull(detector.detect(empty, w, h, 0, true))
            assertNull(detector.detect(IntArray(w * h) { 90 }, w, h, 0, false))
            val dim = requireNotNull(detector.detect(faint, w, h, 0, true))
            assertTrue(dim.bird)
            assertEquals(.67f, dim.point.x, .09f)
            assertEquals(.46f, dim.point.y, .09f)
            assertTrue(dim.height < main.height)

            val contrast = AnimalContrast()
            contrast.apply(empty, w, h, true)
            assertNull(detector.detect(empty, w, h, 0, true))
            contrast.apply(lowContrast, w, h, true)
            val enhanced = requireNotNull(detector.detect(lowContrast, w, h, 0, true))
            assertTrue(enhanced.bird)
            assertEquals(.61f, enhanced.point.x, .09f)
            assertEquals(.49f, enhanced.point.y, .09f)

            val rotated = IntArray(w * h)
            for (y in 0 until h) for (x in 0 until w) rotated[x * h + h - 1 - y] = full[y * w + x]
            val horizontal = requireNotNull(detector.detect(rotated, h, w, 90, true))
            assertEquals(1 - main.point.y, horizontal.point.x, .01f)
            assertEquals(main.point.x, horizontal.point.y, .01f)
            assertEquals(main.width, horizontal.height, .01f)
            assertEquals(main.height, horizontal.width, .01f)

            val times = LongArray(5) {
                val at = SystemClock.elapsedRealtime()
                assertNotNull(detector.detect(full, w, h, 0, true))
                SystemClock.elapsedRealtime() - at
            }
            Log.i("FaunaviaAnimalTest", "initMs=$init medianMs=${times.sorted()[2]} full=$main mixed=$dim")
        }
    }

    @Test fun highResolutionMovementWindowFindsABirdMissedByTheTrackingThumbnail() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val source = BitmapFactory.decodeResource(context.resources, R.drawable.river_cover)
        val river = Bitmap.createBitmap(source, 0, 0, 920, 724)
        val bird = Bitmap.createBitmap(source, 1160, 0, 920, 724)
        val background = river.scale(640, 480)
        val subject = bird.scale(108, 85)
        val image = background.copy(Bitmap.Config.ARGB_8888, true)
        Canvas(image).drawBitmap(subject, 266f, 102f, null)
        val small = image.scale(144, 108)
        val request = ScanPath().next(144, 108, FramePoint(.5f, .3f)).geometry(640, 480)
        val scene = IntArray(144 * 108)
        small.getPixels(scene, 0, 144, 0, 0, 144, 108)
        val pixels = IntArray(request.width * request.height)
        image.getPixels(pixels, 0, request.width, request.left, request.top, request.width, request.height)
        listOf(source, river, bird, background, subject, image, small).forEach { it.recycle() }

        OnDeviceAnimals(context.assets).use { detector ->
            assertNull(detector.detect(scene, 144, 108, 0, true))
            val local = requireNotNull(detector.detect(pixels, request.width, request.height, 0, true))
            val found = request.restore(local)
            assertTrue(found.bird)
            assertEquals(.5f, found.point.x, .04f)
            assertEquals(.3f, found.point.y, .04f)
            assertTrue(found.width in 0.04f..0.15f)
        }
    }
}
