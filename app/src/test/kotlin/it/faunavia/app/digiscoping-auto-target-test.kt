package it.faunavia.app

import kotlin.random.Random
import org.junit.Assert.*
import org.junit.Test

class DigiscopingAutoTargetTest {
    private val tracker = DigiscopingAutoTarget()
    private val zero = ImageShift(0f, 0f)
    private val pixels = Random(87).let { r -> IntArray(144 * 108) { r.nextInt(35, 215) } }

    private fun sample(at: Long, frame: IntArray? = pixels, delta: ImageShift? = zero, turning: Boolean = false) =
        tracker.update(frame, 144, 108, frameCenter, delta, at, 33, continuous = true, turning = turning)

    @Test fun automaticTargetNeedsFreshMatchesAndDoesNotTransferAcrossPans() {
        val first = requireNotNull(sample(100))
        assertNull(first.shift)
        assertNull(sample(133)?.point)
        val locked = requireNotNull(sample(166))
        assertEquals(first.id, locked.id)
        assertNotNull(locked.point)
        assertNotNull(locked.shift)
        assertNull(sample(199, turning = true))
        assertNull(sample(232))
        val next = requireNotNull(sample(265))
        assertNotEquals(first.id, next.id)
        assertNull(next.shift)
        assertNull(sample(298, delta = ImageShift(6f, 0f)))
    }

    @Test fun brieflyOccludedDetailMustMatchAgainBeforeMeasuringSpeed() {
        val first = requireNotNull(sample(100))
        sample(133)
        sample(166)
        assertNull(sample(199, IntArray(pixels.size))?.point)
        assertNull(sample(232)?.shift)
        val found = requireNotNull(sample(265))
        assertEquals(first.id, found.id)
        assertNotNull(found.shift)
        assertNull(sample(298, null))
        assertNull(sample(400, IntArray(pixels.size)))
    }

    @Test fun speedRejectsIsolatedJumpsAndExpires() {
        val speeds = ShutterMotion()
        assertTrue(speeds.speed(100).isNaN())
        speeds.observe(100, zero, 33)
        speeds.observe(133, ImageShift(4f, 0f), 33)
        speeds.observe(166, zero, 33)
        assertEquals(0f, speeds.speed(166), .0001f)
        speeds.observe(199, ImageShift(2f, 0f), 33)
        assertTrue(speeds.speed(199) > .03f)
        speeds.observe(310, zero, 33)
        assertTrue(speeds.speed(310) > .03f)
        assertTrue(speeds.speed(461).isNaN())
        speeds.reset()
        assertTrue(speeds.speed(311).isNaN())
    }

    @Test fun onlyAConfirmedShortExposureRelaxesTheMotionThreshold() {
        fun state(planned: Float?, readiness: ScopeReadiness): ShutterState {
            val shutter = SteadyShutter()
            shutter.arm(100, true)
            repeat(8) { shutter.sample(133L + 33 * it, ImageShift(1.6f, 0f), 33, 16f, readiness, planned) }
            return shutter.state
        }
        assertEquals(ShutterState.WAITING, state(null, ScopeReadiness.READY))
        assertEquals(ShutterState.WAITING, state(4f, ScopeReadiness.READY))
        assertEquals(ShutterState.WAITING, state(.67f, ScopeReadiness.FOCUS))
        assertEquals(ShutterState.CAPTURING, state(.67f, ScopeReadiness.READY))
    }
}
