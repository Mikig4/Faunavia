package it.faunavia.app

import android.hardware.camera2.CameraMetadata.*
import kotlin.math.hypot
import org.junit.Assert.*
import org.junit.Test

class DigiscopingOpticsTest {
    @Test fun shutterNeedsANewQuietIntervalAfterFocusAndExposureSettle() {
        val gate = SteadyShutter()
        gate.arm(0)
        fun sample(t: Long, af: Int?, ae: Int?, seeking: Boolean = false) =
            gate.sample(t, ImageShift(0f, 0f), 40, 16f, scopeReadiness(af, ae, seeking))
        for (now in 40L..240 step 40) sample(now, CONTROL_AF_STATE_PASSIVE_SCAN, CONTROL_AE_STATE_CONVERGED)
        for (now in 280L..480 step 40) sample(now, CONTROL_AF_STATE_FOCUSED_LOCKED, CONTROL_AE_STATE_SEARCHING)
        for (now in 520L..640 step 40) sample(now, CONTROL_AF_STATE_PASSIVE_FOCUSED, CONTROL_AE_STATE_CONVERGED)
        sample(680, null, null, seeking = true)
        for (now in 720L..840 step 40) sample(now, null, null)
        assertEquals(ShutterState.WAITING, gate.state)
        sample(880, null, CONTROL_AE_STATE_FLASH_REQUIRED)
        assertEquals(ShutterState.CAPTURING, gate.state)
        assertEquals(ScopeReadiness.FOCUS, scopeReadiness(CONTROL_AF_STATE_NOT_FOCUSED_LOCKED, null, false))
        assertEquals(ScopeReadiness.FOCUS, scopeReadiness(CONTROL_AF_STATE_PASSIVE_UNFOCUSED, null, false))
        assertEquals(ScopeReadiness.EXPOSURE, scopeReadiness(null, CONTROL_AE_STATE_PRECAPTURE, false))
    }

    @Test fun scopeWaitsLongerAfterTouchAndResetsOnNewMotion() {
        val gate = SteadyShutter(ScopeOptic.SCOPE)
        gate.arm(0)
        for (now in 40L..320 step 40) gate.sample(now, ImageShift(0f, 0f), 40, 16f)
        gate.sample(360, ImageShift(5f, 0f), 40, 16f)
        for (now in 400L..720 step 40) gate.sample(now, ImageShift(0f, 0f), 40, 16f)
        assertEquals(ShutterState.WAITING, gate.state)
        gate.sample(760, ImageShift(0f, 0f), 40, 16f)
        assertEquals(ShutterState.CAPTURING, gate.state)
    }

    @Test fun tapUsesUnrotatedSensorCoordinatesAndTheActualPreviewCrop() {
        val p = FramePoint(.25f, .75f)
        assertEquals(FramePoint(.75f, .75f), p.rotated(-90))
        assertEquals(FramePoint(.25f, .25f), p.rotated(-270))
        assertEquals(MeterBox(2888, 1950, 225), p.rotated(-90).meterBox(4000, 3000, 16f / 9f, .1f))
        assertEquals(MeterBox(1100, 2100, 300), p.meterBox(4000, 3000, 1f, .1f))
        assertEquals(MeterBox(0, 2400, 600), FramePoint(0f, 1f).meterBox(4000, 3000, 4f / 3, .2f))
        assertEquals(MeterBox(0, 0, 1), frameCenter.meterBox(1, 1, 1f, .12f))
    }

    @Test fun blurredOcularStillAcceptsFocusButDarkRimAndFleetingGlintsDoNotRetargetIt() {
        val w = 144
        val h = 108
        val image = IntArray(w * h) { if (hypot(it % w - 45f, it / w - 65f) <= 23) 110 else 0 }
        image[w * 20 + 110] = 255
        assertTrue(illuminatedTap(image, w, h, 45, 65))
        assertNull(DigiscopingSubject.select(image, w, h, 45, 65, ImageShift(0f, 0f), 0))
        assertFalse(illuminatedTap(image, w, h, 67, 65))
        assertFalse(illuminatedTap(image, w, h, 0, 0))
        val eye = requireNotNull(eyepieceCenter(image, w, h))
        assertEquals(45f / w, eye.x, .02f)
        assertEquals(65f / h, eye.y, .02f)
        assertNull(eyepieceCenter(IntArray(w * h), w, h))
        assertNull(eyepieceCenter(IntArray(w * h) { 215 }, w, h))
        val meter = EyepieceMeter()
        repeat(4) { assertFalse(meter.update(eye)) }
        assertTrue(meter.update(eye))
        assertFalse(meter.update(null))
        repeat(8) { assertFalse(meter.update(FramePoint(eye.x + .01f, eye.y))) }
        assertEquals(eye, meter.point)
        repeat(5) { meter.update(null) }
        assertEquals(frameCenter, meter.point)
    }

    @Test fun slowFirstMatchesKeepTheTapButOnlyFreshPairsCanConfirmMotion() {
        val pixels = kotlin.random.Random(437).let { r -> IntArray(192 * 256) { r.nextInt(32, 242) } }
        val subject = requireNotNull(DigiscopingSubject.select(pixels, 192, 256, 96, 128, ImageShift(0f, 0f), 0))
        val match = requireNotNull(subject.locate(pixels, subject.position))
        assertNull(subject.observe(match, 87, false, ageMs = 266))
        assertNull(subject.observe(match, 333, false, ageMs = 114))
        assertEquals(2500L, subject.expiresAt)
        assertFalse(subject.confirmed)
        assertNull(subject.observe(match, 480, false, ageMs = 30))
        assertTrue(subject.confirmed)
        assertNotNull(subject.observe(match, 530, true, ageMs = 20))
        assertNull(subject.observe(match, 580, true, ageMs = 310))
        assertEquals(980L, subject.expiresAt)
        assertFalse(subject.confirmed)
        assertNull(subject.observe(match, 780, true, ageMs = 120))
        assertEquals(1230L, subject.expiresAt)
        assertFalse(subject.confirmed)
    }

    @Test fun aLongStillCaptureRetainsTheTemplateButRequiresNewMeasurements() {
        val pixels = kotlin.random.Random(91).let { r -> IntArray(144 * 108) { r.nextInt(32, 242) } }
        val subject = requireNotNull(DigiscopingSubject.select(pixels, 144, 108, 72, 54, ImageShift(0f, 0f), 0))
        val detail = requireNotNull(subject.locate(pixels, subject.position))
        subject.observe(detail, 50, true)
        assertNotNull(subject.observe(detail, 100, true))
        subject.resumeAfterCapture(3000)
        assertNull(subject.observe(detail, 2970, true, ageMs = 40))
        assertFalse(subject.confirmed)
        assertEquals(5500L, subject.expiresAt)
        assertNull(subject.observe(detail, 3040, true))
        assertTrue(subject.confirmed)
        assertEquals(3490L, subject.expiresAt)
        assertNotNull(subject.observe(detail, 3080, true))
        assertNull(subject.observe(null, 3120, true))
        assertEquals(3530L, subject.expiresAt)
    }

    @Test fun anUnsettledSelectedSubjectCannotLeaveTheShutterWaitingForever() {
        val gate = SteadyShutter()
        gate.arm(0, subject = true)
        for (now in 40L..4000 step 40) gate.sample(now, ImageShift(3f, 0f), 40, 35f)
        assertEquals(ShutterState.TIMED_OUT, gate.state)
        gate.sample(4040, ImageShift(0f, 0f), 40, 35f)
        assertEquals(ShutterState.TIMED_OUT, gate.state)
        gate.reset()
        gate.force()
        assertEquals(ShutterState.READY, gate.state)
    }
}
