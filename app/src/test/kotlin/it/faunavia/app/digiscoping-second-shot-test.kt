package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class DigiscopingSecondShotTest {
    private val still = ImageShift(0f, 0f)
    private val eye = DigiscopingAutoTarget.Reading(5, frameCenter, still, true)
    private fun shot(initial: Long? = 5) = SecondShot(1000, 0, frameCenter, .14f, initial)

    @Test fun volumeOverridesAnAssistedWaitImmediatelyAndNeverForcesAnExpiredFollowUp() {
        val shutter = SteadyShutter()
        shutter.arm(100, subject = true)
        shutter.immediate()
        assertEquals(ShutterState.CAPTURING, shutter.state)
        shutter.arm(1000, sharpEye = true)
        assertEquals(2000L, shutter.timeoutMs)
        shutter.tick(2999)
        assertEquals(ShutterState.WAITING, shutter.state)
        shutter.tick(3000)
        shutter.force()
        assertEquals(ShutterState.TIMED_OUT, shutter.state)
        shutter.immediate()
        assertEquals(ShutterState.CAPTURING, shutter.state)
    }

    @Test fun pressBeforeDetectionBindsOnlyToANearbyEye() {
        val pair = shot(null)
        assertTrue(pair.follows(1000, 0, false, still, 40, eye.copy(id = 8)))
        assertTrue(pair.follows(1040, 0, false, still, 40, null))
        assertTrue(pair.follows(1080, 0, false, still, 40, eye))
        assertFalse(pair.follows(1120, 0, false, still, 40, eye.copy(id = 8)))
        assertFalse(shot(null).follows(1040, 0, false, still, 40, eye.copy(point = FramePoint(.7f, .5f))))
        assertFalse(shot(null).follows(3000, 0, false, still, 40, eye))
    }

    @Test fun transientBlankAfterExposureIsToleratedButNeverLongLossRotationOrPan() {
        val pair = shot()
        assertTrue(pair.follows(1250, 0, false, null, 250, null))
        assertTrue(pair.follows(1290, 0, false, still, 40, eye))
        assertFalse(pair.follows(1800, 0, false, still, 40, eye))
        assertFalse(shot().follows(1040, 90, false, still, 40, eye))
        val jolt = shot()
        assertTrue(jolt.follows(1040, 0, true, null, 40, null))
        assertTrue(jolt.follows(1080, 0, false, still, 40, eye))
        assertFalse(jolt.follows(1160, 0, true, null, 40, null))
        assertFalse(shot(null).follows(1040, 0, true, null, 40, null))
        assertFalse(shot(null).follows(1040, 0, false, ImageShift(5f, 0f), 40, null))
        val pan = shot()
        assertTrue(pan.follows(1160, 0, false, ImageShift(2f, 0f), 40, eye))
        assertFalse(pan.follows(1200, 0, false, ImageShift(2f, 0f), 40, eye))
    }

    @Test fun clearEyeDoesNotTriggerAFocusHuntAndASweepAlreadyStartedMustFinish() {
        val pair = shot()
        assertTrue(pair.settled(.8f, true) { error("already sharp") })
        assertFalse(pair.settled(.3f, false) { error("moving") })
        assertFalse(pair.settled(.3f, true) { false })
        assertFalse(pair.settled(.9f, true) { false })
        assertTrue(pair.settled(.9f, true) { true })
    }

    @Test fun sensorBusyBlurAndMotionDoNotCountTowardsTheSecondExposure() {
        for (optic in ScopeOptic.entries) {
            val pair = shot()
            val eyes = EyeGate().apply { arm(5, 1000) }
            val shutter = SteadyShutter(optic).apply { arm(1000, sharpEye = true) }
            fun sample(t: Long, busy: Boolean = false, q: Float = .9f, scene: ImageShift = still) {
                val focused = eyes.observe(eye, t, q, scene, 40, 8f, ScopeReadiness.READY) { _, quality, stable ->
                    !busy && pair.settled(quality, stable) { true }
                }
                shutter.sample(t, still, 40, 8f, eyeReady = focused)
            }
            for (at in 1040L..1480 step 40L) sample(at, busy = true)
            for (at in 1520L..2000 step 40L) sample(at, q = .25f)
            for (at in 2040L..2440 step 40L) sample(at, scene = ImageShift(0f, .9f))
            assertEquals(ShutterState.WAITING, shutter.state)
            for (at in 2480L until 2440 + optic.settleMs step 40L) sample(at)
            assertEquals(ShutterState.WAITING, shutter.state)
            sample(2440 + optic.settleMs)
            assertEquals(ShutterState.CAPTURING, shutter.state)
        }
    }
}
