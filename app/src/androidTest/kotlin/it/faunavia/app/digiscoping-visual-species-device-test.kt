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
class DigiscopingVisualSpeciesDeviceTest {
    @Test fun packagedClassifierRecognisesTheKingfisherInBothOrientations() {
        val ctx = InstrumentationRegistry.getInstrumentation().targetContext
        val names = ctx.assets.open("visual-species.txt").bufferedReader().use { it.readLines() }
        assertEquals(707, names.size)
        assertEquals(705, names.filter { it != "?" }.map { it.substringBefore('\t') }.distinct().size)
        assertEquals("?", names[638])
        assertEquals("Erithacus rubecula\tPettirosso", names[262])
        val source = BitmapFactory.decodeResource(ctx.resources, R.drawable.river_cover)
        val bird = Bitmap.createBitmap(source, 1395, 125, 561, 547)
        val w = 128
        val h = 124
        val resized = bird.scale(w, h)
        val pixels = IntArray(w * h)
        resized.getPixels(pixels, 0, w, 0, 0, w, h)
        listOf(source, bird, resized).forEach { it.recycle() }
        val rotated = IntArray(w * h)
        for (y in 0 until h) for (x in 0 until w) rotated[x * h + h - 1 - y] = pixels[y * w + x]
        val hint = AnimalHint(frameCenter, .42f, .6f, true)
        val start = SystemClock.elapsedRealtime()
        OnDeviceSpecies(ctx.assets).use { classifier ->
            val init = SystemClock.elapsedRealtime() - start
            val before = SystemClock.elapsedRealtime()
            val upright = classifier.classify(AnimalCrop(pixels, w, h, 0, 100, hint)).first()
            val elapsed = SystemClock.elapsedRealtime() - before
            val landscape = classifier.classify(AnimalCrop(rotated, h, w, 90, 200, hint)).first()
            assertEquals("Alcedo atthis", upright.scientific)
            assertEquals("Martin pescatore", upright.name)
            assertTrue(upright.score > .55f)
            assertEquals(upright.scientific, landscape.scientific)
            assertEquals(upright.score, landscape.score, .005f)
            assertTrue(classifier.classify(AnimalCrop(pixels, w, h, 0, 300, hint.copy(bird = false))).isEmpty())
            Log.i("FaunaviaSpeciesTest", "initMs=$init firstMs=$elapsed top=$upright")
        }
    }
}
