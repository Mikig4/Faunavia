package it.faunavia.app

import androidx.test.ext.junit.runners.AndroidJUnit4
import androidx.test.platform.app.InstrumentationRegistry
import java.nio.FloatBuffer
import kotlin.math.PI
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.random.Random
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class FieldCallClassifierTest {
    private val samples = FieldCallClassifier.SAMPLES

    @Test fun packagedModelRunsOnTheDeviceAndIgnoresSilenceAndWhiteHiss() {
        val assets = InstrumentationRegistry.getInstrumentation().targetContext.assets
        FieldCallClassifier(assets).use { classifier ->
            assertTrue(classifier.classify(ShortArray(samples)).isEmpty())
            assertTrue(classifier.classify(ShortArray(samples) { 300 }).isEmpty())
            val random = Random(42)
            assertTrue(classifier.classify(ShortArray(samples) { random.nextInt(-50, 51).toShort() }).isEmpty())

            // Exercise the real packaged graph and its quantised MatMul on Android.
            // A synthetic frequency sweep has no species ground truth.
            val sweep = ShortArray(samples) {
                val t = it / 44100.0
                (15000 * sin(2 * PI * t * (900 + 760 * t))).roundToInt().toShort()
            }
            assertTrue(fieldCallInput(sweep, FloatBuffer.allocate(144000)))
            val proposals = classifier.classify(sweep)
            assertTrue(proposals.all { it.score in .15f..1f && it.name.isNotBlank() && ' ' in it.scientific })
            assertEquals(proposals.sortedByDescending { it.score }, proposals)
            assertTrue(classifier.classify(ShortArray(samples)).isEmpty())
        }
    }

    @Test fun onlyTheLastThreeSecondsAreResampledAndHighFrequenciesKeepTheirPitch() {
        val buffer = FloatBuffer.allocate(144000)
        assertFalse(fieldCallInput(ShortArray(samples - 1), buffer))
        val held = ShortArray(samples + 44100) { if (it < 44100) 14000 else 0 }
        assertFalse(fieldCallInput(held, buffer))
        for (i in 0 until samples) {
            held[44100 + i] = (16384 * sin(2 * PI * 8000 * i / 44100)).roundToInt().toShort()
        }
        assertTrue(fieldCallInput(held, buffer))
        assertEquals(144000, buffer.remaining())
        for (i in 16 until 144000 - 16 step 53) {
            assertEquals(.5 * sin(2 * PI * 8000 * i / 48000), buffer[i].toDouble(), .001)
        }
    }
}
