package it.faunavia.app

import kotlin.math.PI
import kotlin.math.sin
import kotlin.random.Random
import org.junit.Assert.*
import org.junit.Test

class FieldCallBearingTest {
    private val bird = CallGuess("Turdus merula", "Merlo", .81f)
    private val sweep = CallSweep(bird, 0)
    private var time = 0L
    private var end = 0L

    private fun hold(degrees: Double?, duration: Int) {
        repeat(duration / 100) {
            time += 100
            sweep.pose(time, degrees)
        }
    }

    private fun reading(contrast: Double?, lag: Long = 0) {
        end += FieldCallClassifier.SAMPLES
        sweep.listen(end, time - lag, contrast, time)
    }

    private fun complete(vararg levels: Double) {
        // Start near the +/-180° discontinuity and turn right across it.
        sweep.pose(0, 170.0)
        val angles = listOf(130.0, 170.0, -150.0, -150.0, 170.0, 130.0)
        levels.forEachIndexed { index, level ->
            hold(angles[index], 3200)
            reading(level)
        }
    }

    @Test fun matchingPeaksGuideRelativeToCurrentPoseAndExpire() {
        complete(10.0, 14.0, 22.0, 23.0, 14.0, 11.0)
        assertTrue(sweep.guidance(time).contains("a destra"))
        hold(-151.0, 200)
        assertTrue(sweep.guidance(time).contains("davanti"))
        hold(null, 300)
        assertFalse(sweep.guidance(time).contains("netto"))
        hold(-110.0, 200)
        assertTrue(sweep.guidance(time).contains("a sinistra"))
        hold(-110.0, 20_000)
        assertTrue(sweep.guidance(time).contains("scaduta"))
    }

    @Test fun flatPassNeverSuggestsADirection() {
        complete(18.0, 17.0, 16.0, 11.0, 11.0, 25.0)
        assertTrue(sweep.guidance(time).contains("Nessun settore"))
    }

    @Test fun contradictoryPassesNeverSuggestADirection() {
        complete(10.0, 30.0, 14.0, 11.0, 13.0, 25.0)
        assertTrue(sweep.guidance(time).contains("Nessun settore"))
    }

    @Test fun onePassOrOverlappingWindowsCannotCountTwice() {
        complete(10.0, 13.0, 20.0)
        assertFalse(sweep.guidance(time).contains("netto"))
        hold(-150.0, 3200)
        sweep.listen(end + CallBuffer.RATE, time, 30.0, time)
        assertEquals(3, sweep.step)
        reading(20.0)
        assertEquals(4, sweep.step)
    }

    @Test fun noRotationSensorOrSwitchedInputStopsSearch() {
        assertTrue(sweep.guidance(2100).contains("Sensore"))
        sweep.pose(2200, 0.0)
        assertTrue(sweep.guidance(2200).contains("Sensore"))
        val changed = CallSweep(bird, 0)
        changed.pose(0, 0.0)
        changed.stop("Ingresso cambiato")
        changed.pose(100, -40.0)
        assertEquals("Ingresso cambiato", changed.guidance(100))
    }

    @Test fun silenceDoesNotLeaveSearchActiveIndefinitely() {
        sweep.pose(0, 0.0)
        hold(-40.0, 90_000)
        reading(null)
        assertTrue(sweep.guidance(time).contains("insufficienti"))
        assertEquals(0, sweep.step)
    }

    @Test fun entireWindowMustHaveStablePoseAndFreshTime() {
        sweep.pose(0, 0.0)
        hold(-40.0, 1900)
        hold(-5.0, 100)
        hold(-40.0, 1400)
        reading(25.0)
        assertEquals(0, sweep.step)
        time += 500
        hold(-40.0, 2100)
        reading(25.0)
        assertEquals(0, sweep.step)
        hold(-40.0, 1100)
        reading(25.0, 900)
        sweep.listen(end, null, 25.0, time)
        reading(null)
        assertEquals(0, sweep.step)
        hold(-40.0, 3000)
        reading(25.0, 2500)
        assertEquals(0, sweep.step)
        reading(25.0)
        assertEquals(1, sweep.step)
    }

    @Test fun audioGapsOnlyDisableDirectionUntilTheWholeWindowIsContinuous() {
        val buffer = CallBuffer()
        val second = ShortArray(CallBuffer.RATE)
        fun window() = requireNotNull(buffer.latest(3 * second.size, 0))
        for (i in 1..3) buffer.append(second, second.size, i * 1000L)
        assertEquals(3000L, window().endMs)
        buffer.append(second, second.size, 4700L)
        assertNull(window().endMs)
        buffer.append(second, second.size, 5700L)
        buffer.append(second, second.size, 6700L)
        assertEquals(6700L, window().endMs)
    }

    @Test fun phoneBackDirectionIsIndependentOfRollAndNeedsVerticalPhone() {
        val rotation = FloatArray(9)
        assertNull(callHeading(rotation))
        rotation[2] = -1f
        assertEquals(90.0, requireNotNull(callHeading(rotation)), .01)
        rotation[3] = 1f
        assertEquals(90.0, requireNotNull(callHeading(rotation)), .01)
        rotation[2] = 0f
        rotation[5] = -1f
        assertEquals(0.0, requireNotNull(callHeading(rotation)), .01)
    }

    @Test fun onlyDistinctUnclippedBurstsOfTheChosenSpeciesCount() {
        val random = Random(31)
        val noise = ShortArray(FieldCallClassifier.SAMPLES) { random.nextInt(-200, 201).toShort() }
        fun signal(amplitude: Int, hz: Int) = ShortArray(noise.size) { i ->
            val y = if (i % CallBuffer.RATE < 10_000) amplitude * sin(2 * PI * i * hz / CallBuffer.RATE) else 0.0
            (noise[i] + y).toInt().toShort()
        }
        fun score(samples: ShortArray, guesses: List<CallGuess> = listOf(bird)) =
            callContrast(bird.scientific, guesses, samples)
        val song = signal(8000, 3200)
        val other = CallGuess("Sturnus vulgaris", "Storno", .74f)
        assertNull(score(song, listOf(other)))
        assertNull(score(song, listOf(bird, other)))
        assertNull(score(song, listOf(bird.copy(score = .20f))))
        assertNull(score(noise))
        assertNull(score(signal(16000, 100)))
        assertNull(score(ShortArray(noise.size)))
        assertNull(score(noise.copyOf().apply { this[1000] = 31000 }))
        assertTrue(requireNotNull(score(song)) > requireNotNull(score(signal(4000, 3200))) + 4)
        song[10] = Short.MAX_VALUE
        assertNull(score(song))
    }
}
