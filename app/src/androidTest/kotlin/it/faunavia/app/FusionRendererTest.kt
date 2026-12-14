package it.faunavia.app

import android.graphics.Bitmap
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PixelFormat
import android.media.ImageReader
import android.os.SystemClock
import android.util.Size
import android.view.Surface
import androidx.test.ext.junit.runners.AndroidJUnit4
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlin.random.Random
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class FusionRendererTest {
    @Test fun previewChoosesMoreSensorPixelsAtVideoSpeedAndRetainsCompatibleFallback() {
        val baseline = Size(1280, 960)
        val medium = Size(1440, 1080)
        val large = Size(1920, 1440)
        val still = Size(4000, 3000)
        val sizes = listOf(still, Size(1920, 1080), medium, baseline, large)
        assertEquals(large, selectPreviewSize(sizes, still, false) { 33_333_333L })
        assertEquals(medium, selectPreviewSize(sizes, still, false) { if (it == large) 66_666_666L else 33_333_333L })
        assertEquals(baseline, selectPreviewSize(sizes, still, true) { error("Unnecessary lookup") })
        assertEquals(baseline, selectPreviewSize(listOf(baseline), still, false) { 0L })
    }

    @Test fun liveOutputBlendsSteadyNoiseAndShowsNewDetailAndPansOnTheCurrentFrame() {
        val w = 144
        val h = 108
        val random = Random(82)
        val pixels = IntArray(w * h) {
            val v = random.nextInt(45, 205)
            Color.rgb(v, v, v)
        }
        val texture = Bitmap.createBitmap(pixels, w, h, Bitmap.Config.ARGB_8888)
        val patch = Paint()
        val inputs = ArrayBlockingQueue<Surface>(1)
        val done = CountDownLatch(1)
        val reader = ImageReader.newInstance(w, h, PixelFormat.RGBA_8888, 3)
        val renderer = FusionRenderer(reader.surface, Size(w, h), false, { inputs.offer(it) }, {})
        renderer.eyeHint = FramePoint(.4f, .55f)
        renderer.start()
        var producer: Surface? = null
        try {
            val input = requireNotNull(inputs.poll(8, TimeUnit.SECONDS)) { "EGL did not produce a camera input" }
            producer = input
            fun frame(value: Int, sceneX: Int = 0): Int {
                val canvas = input.lockCanvas(null)
                try {
                    canvas.drawColor(Color.BLACK)
                    canvas.drawBitmap(texture, null, android.graphics.Rect(sceneX, 0, w + sceneX, h), null)
                    patch.color = Color.rgb(value, value, value)
                    canvas.drawRect(65f, 47f, 79f, 61f, patch)
                } finally { input.unlockCanvasAndPost(canvas) }
                val deadline = SystemClock.uptimeMillis() + 3000
                while (SystemClock.uptimeMillis() < deadline) {
                    reader.acquireLatestImage()?.use { img ->
                        val plane = img.planes[0]
                        return plane.buffer.get(h / 2 * plane.rowStride + w / 2 * plane.pixelStride).toInt() and 255
                    }
                    SystemClock.sleep(2)
                }
                error("No rendered frame")
            }
            val deadline = SystemClock.uptimeMillis() + 8000
            do {
                frame(90)
                SystemClock.sleep(28)
            } while ((renderer.latest?.historyWeight ?: 0f) < 0.6f && SystemClock.uptimeMillis() < deadline)
            assertTrue("Automatic fusion never engaged: ${renderer.latest}", (renderer.latest?.historyWeight ?: 0f) >= 0.6f)
            assertTrue("Small differences should be averaged", frame(98) in 91..96)
            val crop = requireNotNull(renderer.latest?.eyePatch)
            assertEquals(98, crop.luma[(h / 2 - crop.top) * EyePatch.SIDE + w / 2 - crop.left])
            // An off-centre, asymmetric pattern verifies crop orientation and packed row stride.
            val raw = requireNotNull(renderer.latest?.subjectLuma)
            for (i in crop.luma.indices step 31) {
                val index = (crop.top + i / EyePatch.SIDE) * w + crop.left + i % EyePatch.SIDE
                assertEquals(raw[index], crop.luma[i])
            }
            SystemClock.sleep(28)
            assertTrue("A moving detail must appear now", frame(220) in 218..222)
            SystemClock.sleep(28)
            assertTrue("Visual pan must show current pixels without a gyro", frame(214, sceneX = 5) in 212..216)
            assertEquals(0f, requireNotNull(renderer.latest).historyWeight, 0f)
            renderer.movingUntil = Long.MAX_VALUE
            assertTrue("Pan must show the live frame", frame(54) in 52..56)
            assertNull(renderer.latest?.eyePatch)
            assertEquals(0f, requireNotNull(renderer.latest).historyWeight, 0f)
        } finally {
            producer?.release()
            renderer.close { done.countDown() }
            done.await(5, TimeUnit.SECONDS)
            reader.close()
            texture.recycle()
        }
    }

    @Test fun requestedTileReadsNativeColoursAndLeavesEyeTextureAndLivePanIntact() {
        val width = 640
        val height = 480
        val inputs = ArrayBlockingQueue<Surface>(1)
        val done = CountDownLatch(1)
        val reader = ImageReader.newInstance(width, height, PixelFormat.RGBA_8888, 3)
        val renderer = FusionRenderer(reader.surface, Size(width, height), false, { inputs.offer(it) }, {})
        renderer.eyeHint = FramePoint(.7f, .8f)
        renderer.start()
        var producer: Surface? = null
        try {
            val input = requireNotNull(inputs.poll(8, TimeUnit.SECONDS))
            producer = input
            val window = ScanWindow(FramePoint(.78f, .70f), .44f, .60f)
            val zone = window.geometry(width, height)
            val expected = Color.rgb(204, 22, 111)
            val detail = Paint().apply { color = expected }
            fun frame(scan: Boolean): FusionRenderer.Measurement {
                val canvas = input.lockCanvas(null)
                try {
                    canvas.drawColor(Color.rgb(14, 81, 150))
                    // An asymmetric one-pixel feature would disappear on the 144 px tracking grid.
                    canvas.drawRect(431f, 372f, 432f, 373f, detail)
                    if (scan) renderer.requestTile = ScanRequest(window, SystemClock.uptimeMillis(), 0)
                } finally { input.unlockCanvasAndPost(canvas) }
                val deadline = SystemClock.uptimeMillis() + 3000
                while (SystemClock.uptimeMillis() < deadline) {
                    reader.acquireLatestImage()?.use { return requireNotNull(renderer.latest) }
                    SystemClock.sleep(2)
                }
                error("No live frame")
            }

            frame(false)
            var measurement = frame(true)
            if (measurement.tile == null) measurement = frame(true)
            val tile = requireNotNull(measurement.tile)
            assertEquals(zone, tile.geometry)
            assertTrue(tile.geometry.width > measurement.width)
            val pixels = tile.argb()
            val index = (372 - zone.top) * zone.width + 431 - zone.left
            // GL_LINEAR on the external texture can round a channel by one code value at a pixel centre.
            // Compare channels independently so swapping colours or shifting one pixel still fails.
            fun assertColour(original: Int, actual: Int) {
                assertEquals(255, Color.alpha(actual))
                for (shift in 0..16 step 8) {
                    val channel = original ushr shift and 255
                    val measured = actual ushr shift and 255
                    assertEquals("channel at bit $shift", channel.toDouble(), measured.toDouble(), 1.0)
                }
            }
            assertColour(expected, pixels[index])
            assertColour(Color.rgb(14, 81, 150), pixels[index + 1])
            val eye = requireNotNull(measurement.eyePatch)
            val luminance = (77 * 204 + 150 * 22 + 29 * 111) shr 8
            val observed = eye.luma[(372 - eye.top) * EyePatch.SIDE + 431 - eye.left]
            assertEquals(luminance.toDouble(), observed.toDouble(), 1.0)
            assertNull(frame(false).tile)
            renderer.movingUntil = Long.MAX_VALUE
            val pan = frame(true)
            assertNull(pan.tile)
            assertNull(pan.eyePatch)
            assertEquals(0f, pan.historyWeight, 0f)
        } finally {
            producer?.release()
            renderer.close { done.countDown() }
            done.await(5, TimeUnit.SECONDS)
            reader.close()
        }
    }
}
