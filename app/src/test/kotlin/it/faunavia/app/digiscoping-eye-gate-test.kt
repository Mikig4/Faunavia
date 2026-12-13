package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class DigiscopingEyeGateTest {
    private val still = ImageShift(0f, 0f)
    private val good = DigiscopingAutoTarget.Reading(5, frameCenter, still, true)
    private val gate = EyeGate()

    private fun frame(at: Long, target: DigiscopingAutoTarget.Reading? = good, q: Float = .85f,
        scene: ImageShift? = still, focus: Boolean = true, state: ScopeReadiness = ScopeReadiness.READY,
    ) = gate.observe(target, at, q, scene, 40, 8f, state) { _, _, _ -> focus }

    @Test fun armBeforeDetectionWaitsForOneEyeWithoutAcceptingASubstitute() {
        gate.arm(null, 100)
        assertFalse(frame(100))
        assertFalse(frame(140, good.copy(eye = false)))
        assertNull(gate.pinned)
        assertFalse(frame(180))
        assertEquals(5L, gate.pinned)
        assertTrue(frame(220))
        assertFalse(frame(260, null))
        assertFalse(frame(300, good.copy(id = 9)))
        assertFalse(frame(340, good.copy(id = 9)))
        assertEquals(EyeWait.LOST, gate.wait)
        assertFalse(frame(380))
        assertTrue(frame(420))
        gate.reset()
        assertNull(gate.pinned)
        assertNull(gate.wait)
    }

    @Test fun bothSubjectAndSceneMustBeSteadyAfterTheLensSettles() {
        gate.arm(5, 0)
        assertFalse(frame(40, focus = false))
        assertEquals(EyeWait.REFINE, gate.wait)
        assertFalse(frame(80))
        assertTrue(frame(120))
        assertFalse(frame(160, scene = null))
        assertFalse(frame(200, scene = ImageShift(.7f, 0f)))
        assertFalse(frame(240, good.copy(shift = ImageShift(0f, .8f))))
        assertFalse(frame(280, state = ScopeReadiness.EXPOSURE))
        assertEquals(EyeWait.LIGHT, gate.wait)
        assertFalse(frame(320, q = Float.NaN))
        assertFalse(frame(360, q = .25f))
        assertFalse(frame(400))
        assertTrue(frame(440))
    }

    @Test fun aBreakRestartsTheFullSettleTimeAndTimeoutCannotBeForced() {
        for (optic in ScopeOptic.entries) {
            val shutter = SteadyShutter(optic)
            fun run(t: Long, clear: Boolean) {
                shutter.sample(t, still, 40, 8f, trackedExposureMs = 1f, eyeReady = clear)
            }
            shutter.arm(0, sharpEye = true)
            for (at in 40L until optic.settleMs step 40L) run(at, true)
            run(optic.settleMs, false)
            for (at in optic.settleMs + 40 until 2 * optic.settleMs step 40L) run(at, true)
            assertEquals(ShutterState.WAITING, shutter.state)
            run(2 * optic.settleMs, true)
            assertEquals(ShutterState.CAPTURING, shutter.state)
            shutter.arm(1000, sharpEye = true)
            for (at in 1040L..7000L step 40L) run(at, false)
            shutter.force()
            assertEquals(ShutterState.TIMED_OUT, shutter.state)
        }
    }

    @Test fun staleNativeCropRejectsAnEyeOutsideItsSupport() {
        val crop = EyePatch(1920, 1080, 912, 492)
        assertTrue(crop.score(FramePoint(.52f, .5f)).isNaN())
        assertEquals(0f, crop.score(frameCenter), 0f)
    }
}
