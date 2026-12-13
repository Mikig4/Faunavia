package it.faunavia.app

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import androidx.exifinterface.media.ExifInterface
import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.io.ByteArrayOutputStream
import java.io.File
import kotlin.random.Random
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class DigiscopingBurstFusionTest {
    private val context = InstrumentationRegistry.getInstrumentation().targetContext
    private val width = 768
    private val height = 576

    @Test fun registeredJpegsReduceNoiseKeepMovingSubjectAndApplyExifOnce() {
        withBurst { frames ->
            val originals = frames.map { File(it.uri.path!!).readBytes() }
            val buffer = ByteArrayOutputStream()
            assertTrue(fuseBurst(context.contentResolver, frames, 2, buffer))
            val bytes = buffer.toByteArray()
            val result = checkNotNull(BitmapFactory.decodeByteArray(bytes, 0, bytes.size))
            val chosen = checkNotNull(BitmapFactory.decodeByteArray(originals[2], 0, originals[2].size))
            try {
                assertEquals(height, result.width)
                assertEquals(width, result.height)
                fun upright(x: Int, y: Int) = result.getPixel(height - 1 - y, x) and 255
                assertTrue(upright(365, 270) > 210)
                assertTrue(upright(445, 270) < 70)
                var before = 0L
                var after = 0L
                for (y in 120 until 450) for (x in 160 until 300) {
                    val a = (chosen.getPixel(x, y) and 255) - scene(x, y, true)
                    val b = upright(x, y) - scene(x, y, true)
                    before += a * a
                    after += b * b
                }
                assertTrue("static squared error before=$before after=$after", after < before * 0.8)
                frames.forEachIndexed { index, frame -> assertArrayEquals(originals[index], File(frame.uri.path!!).readBytes()) }
            } finally { result.recycle(); chosen.recycle() }
        }
    }

    @Test fun ambiguousOrInsufficientBurstDoesNotPublishARecompressedCopy() {
        withBurst(flat = true) { frames ->
            val buffer = ByteArrayOutputStream()
            assertFalse(fuseBurst(context.contentResolver, frames, 2, buffer))
            assertEquals(0, buffer.size())
        }
        withBurst { frames ->
            val buffer = ByteArrayOutputStream()
            val mixed = frames.take(3)
            orient(File(mixed.first().uri.path!!), ExifInterface.ORIENTATION_NORMAL)
            assertFalse(fuseBurst(context.contentResolver, mixed, 2, buffer))
            assertFalse(fuseBurst(context.contentResolver, listOf(frames[0], frames[0], frames[2]), 2, buffer))
            assertEquals(0, buffer.size())
        }
    }

    private fun scene(x: Int, y: Int, reference: Boolean): Int {
        if (x in 320..490 && y in 220..320) {
            val left = if (reference) 345 else 425
            return if (x in left..left + 40 && y in 250..290) 225 else 55
        }
        val hash = (x shr 2) * 73856093 xor ((y shr 2) * 19349663)
        return 64 + ((hash xor (hash ushr 11)) and 127)
    }

    private fun withBurst(flat: Boolean = false, test: (List<ScopeFrame>) -> Unit) {
        val files = mutableListOf<File>()
        try {
            // Odd half-pixel offsets exercise interpolation as well as integral motion.
            val offsets = listOf(-7.5 to 4, -4.0 to -8, 0.0 to 0, 4.0 to 8, 8.5 to -4)
            val frames = offsets.mapIndexed { index, (dx, dy) ->
                val random = Random(index)
                val pixels = IntArray(width * height) {
                    val x = it % width - dx
                    val y = it / width - dy
                    val left = kotlin.math.floor(x).toInt()
                    val a = scene(left, y, index == 2)
                    val sample = if (x == left.toDouble()) a else (a + scene(left + 1, y, index == 2)) / 2
                    val light = if (flat) 120 else sample + random.nextInt(-10, 11)
                    -0x1000000 or (light * 0x10101)
                }
                val file = File.createTempFile("burst", ".jpg", context.cacheDir)
                files.add(file)
                val bitmap = Bitmap.createBitmap(pixels, width, height, Bitmap.Config.ARGB_8888)
                try {
                    file.outputStream().use { assertTrue(bitmap.compress(Bitmap.CompressFormat.JPEG, 100, it)) }
                } finally { bitmap.recycle() }
                orient(file, ExifInterface.ORIENTATION_ROTATE_90)
                ScopeFrame(Uri.fromFile(file), if (index == 2) 10.0 else 8.0, index.toLong())
            }
            test(frames)
        } finally { files.forEach { it.delete() } }
    }

    private fun orient(file: File, orientation: Int) {
        ExifInterface(file.absolutePath).apply {
            setAttribute(ExifInterface.TAG_ORIENTATION, orientation.toString())
            saveAttributes()
        }
    }
}
