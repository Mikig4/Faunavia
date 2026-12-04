package it.faunavia.app

import kotlin.math.abs
import kotlin.math.hypot
import kotlin.random.Random
import org.junit.Assert.*
import org.junit.Test

class DigiscopingMotionTest {
    private val width = 144
    private val height = 108
    private val noise = Random(48593).let { r -> IntArray(width * height) { r.nextInt(35, 218) } }
    private val tracker = BinocularTracker(width, height)

    private fun binocular(dx: Int, dy: Int, detail: Boolean = true): IntArray = IntArray(noise.size) { i ->
        val x = i % width
        val y = i / width
        val distance = hypot((x - width / 2).toDouble(), (y - height / 2).toDouble())
        when {
            distance > 42 -> 0
            distance > 39 -> 128
            detail -> noise[(y - dy) * width + x - dx]
            else -> 80
        }
    }

    @Test fun followsSceneInsideStationaryEyepieceWithMovingForeground() {
        val next = binocular(3, -2)
        for (y in 42..56) for (x in 77..95) next[y * width + x] = noise[y * width + x]
        val shift = requireNotNull(tracker.motion(binocular(0, 0), next))
        assertEquals(3f, shift.x, 0.25f)
        assertEquals(-2f, shift.y, 0.25f)
        assertNull(tracker.motion(binocular(0, 0), IntArray(noise.size)))
        assertNull(tracker.motion(binocular(0, 0, false), binocular(0, 0, false)))
    }

    @Test fun compensatedPreviewReducesJitterAndFollowsLongerPansWithinTheCrop() {
        val correction = PreviewCorrection()
        var previous = 0f
        for (i in 0..15) {
            val position = if (i % 2 == 0) 3f else -3f
            val offset = correction.update(ImageShift(position - previous, 0f), 33, width, height)
            assertTrue(abs(position + offset.x) < 1f)
            previous = position
        }
        repeat(30) { correction.update(ImageShift(3f, 0f), 33, width, height) }
        assertTrue(abs(correction.offset.x) <= width * (1f - 1f / STABILIZED_SCALE) / 2)
        assertTrue(abs(correction.update(null, 500, width, height).x) < 0.1f)
    }

    @Test fun tapMotionAndMissingFramesResetTheIntervalAndLongExposuresRequireLessMotion() {
        val gate = SteadyShutter()
        gate.arm(1000)
        for (now in 1040L..1200L step 40) gate.sample(now, ImageShift(3f, 0f), 40, 12f)
        for (now in 1240L..1360L step 40) gate.sample(now, ImageShift(0f, 0f), 40, 12f)
        gate.sample(1400, null, 40, 12f)
        for (now in 1440L..1600L step 40) gate.sample(now, ImageShift(0.5f, 0f), 40, 100f)
        assertEquals(ShutterState.WAITING, gate.state)
        for (now in 1640L..1760L step 40) gate.sample(now, ImageShift(0.5f, 0f), 40, 12f)
        assertEquals(ShutterState.WAITING, gate.state)
        gate.sample(1800, ImageShift(0.5f, 0f), 40, 12f)
        assertEquals(ShutterState.CAPTURING, gate.state)
    }

    @Test fun pausedOrBlankPreviewTimesOutWithoutShootingAndCanRetryOrOverride() {
        val gate = SteadyShutter()
        gate.arm(500)
        gate.sample(800, ImageShift(0f, 0f), 300, 10f)
        gate.tick(2500)
        assertEquals(ShutterState.TIMED_OUT, gate.state)
        gate.sample(2540, ImageShift(0f, 0f), 40, 10f)
        assertEquals(ShutterState.TIMED_OUT, gate.state)
        gate.arm(2550)
        gate.reset()
        gate.tick(5000)
        assertEquals(ShutterState.READY, gate.state)
        gate.arm(6000)
        gate.tick(8000)
        gate.force()
        assertEquals(ShutterState.CAPTURING, gate.state)
    }
}
