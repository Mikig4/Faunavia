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

    private fun binocular(dx: Int, dy: Int, detail: Boolean = true, cx: Int = width / 2, cy: Int = height / 2,
        radius: Int = 42): IntArray = IntArray(noise.size) { i ->
        val x = i % width
        val y = i / width
        val distance = hypot((x - cx).toDouble(), (y - cy).toDouble())
        when {
            distance > radius -> 0
            distance > radius - 3 -> 128
            detail -> noise[(y - dy) * width + x - dx]
            else -> 80
        }
    }

    @Test fun followsMagnifiedJitterBehindTheOcularRim() {
        val previous = binocular(0, 0)
        for ((dx, dy) in listOf(3 to -2, 12 to -8, -15 to 9, 17 to 7, -9 to -13)) {
            val shift = tracker.motion(previous, binocular(dx, dy))
            assertNotNull("Lost scene moving by ($dx, $dy)", shift)
            assertEquals(dx.toFloat(), shift!!.x, 0.4f)
            assertEquals(dy.toFloat(), shift.y, 0.4f)
        }
    }

    @Test fun findsSceneDetailsInASmallOffCentreMovingEyepiece() {
        val previous = binocular(0, 0, cx = 45, cy = 65, radius = 23)
        val next = binocular(3, -2, cx = 47, cy = 62, radius = 23)
        val shift = requireNotNull(tracker.motion(previous, next)) { "Lost scene in a small off-centre eyepiece" }
        assertEquals(3f, shift.x, 0.4f)
        assertEquals(-2f, shift.y, 0.4f)
    }

    @Test fun telephotoPreviewCompensatesAlternatingMagnifiedJitterWithoutArmingTheShutter() {
        val correction = PreviewCorrection(3.5)
        val gate = SteadyShutter()
        gate.arm(0)
        val target = requireNotNull(DigiscopingSubject.select(binocular(0, 0), width, height, 72, 54, correction.offset, 0))
        for (frame in 1..12) {
            val direction = if (frame % 2 == 0) -1 else 1
            val current = binocular(8 * direction, 9 * direction)
            val match = requireNotNull(target.locate(current, target.position))
            val shift = target.observe(match, frame * 33L, true)
            val offset = correction.hold(target.desiredOffset)
            assertTrue(abs(8 * direction + offset.x * width) < 1)
            assertTrue(abs(9 * direction + offset.y * height) < 1)
            gate.sample(frame * 33L, shift, 33, 12f)
        }
        assertEquals(ShutterState.WAITING, gate.state)
    }

    @Test fun unrelatedOrRepetitiveMagnifiedFramesCannotConfirmStillness() {
        val unrelated = Random(829).let { r -> IntArray(noise.size) { r.nextInt(35, 218) } }
        assertNull(tracker.motion(noise, unrelated))
        val repeated = IntArray(noise.size) { i -> 35 + (i % width % 8) * 12 + (i / width % 8) * 11 }
        assertNull(tracker.motion(repeated, repeated))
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

    @Test fun freeViewRespondsOnTheFirstLargePanAndPassesSustainedSlowPansWithoutGyro() {
        val correction = PreviewCorrection()
        assertEquals(0f, correction.free(ImageShift(6f, 0f), 33, width, height, false).x, 0f)
        repeat(12) { correction.free(ImageShift(0.7f, 0f), 33, width, height, false) }
        assertTrue(abs(correction.offset.x * width) < 0.1f)
        val small = correction.free(ImageShift(-1f, 0f), 33, width, height, false)
        assertTrue(small.x > 0 && small.x * width < 1f)
        assertTrue(abs(correction.free(ImageShift(-1f, 0f), 33, width, height, true).x) < small.x)
    }

    @Test fun volumeWaitsForTheTappedBirdEvenWithAStillBackgroundAndSteadyDisplay() {
        fun bird(dx: Int, visible: Boolean = true) = noise.copyOf().also { image ->
            if (visible) for (y in 43..62) for (x in 57..77) image[y * width + x + dx] = noise[(y - 31) * width + x + 24]
        }
        val correction = PreviewCorrection(3.5)
        val target = requireNotNull(DigiscopingSubject.select(bird(0), width, height, 67, 53, correction.offset, 0))
        val gate = SteadyShutter()
        gate.arm(0, subject = true)
        fun sample(time: Long, image: IntArray) {
            val found = target.locate(image, target.position)
            val raw = target.observe(found, time, true)
            gate.sample(time, raw, 40, 16f)
            if (found != null) correction.hold(target.desiredOffset)
        }
        for (i in 1..60) {
            val dx = if (i % 2 == 0) 8 else -8
            sample(i * 40L, bird(dx))
            assertEquals(67f, target.position.x + correction.offset.x * width, 0.4f)
            assertEquals(67f + dx, target.position.x, 0.4f)
            assertEquals(ShutterState.WAITING, gate.state)
        }
        sample(2440, bird(0, visible = false))
        assertFalse(target.confirmed)
        for (time in 2480L..2640L step 40) sample(time, bird(6))
        assertEquals(ShutterState.WAITING, gate.state)
        sample(2680, bird(6))
        assertEquals(ShutterState.CAPTURING, gate.state)
    }

    @Test fun rejectsDarkFlatAmbiguousAndOffFrameTargetsAndReleasesAtTheCropLimit() {
        val zero = ImageShift(0f, 0f)
        assertNull(DigiscopingSubject.select(IntArray(noise.size), width, height, 40, 40, zero, 0))
        assertNull(DigiscopingSubject.select(IntArray(noise.size) { 90 }, width, height, 40, 40, zero, 0))
        assertNull(DigiscopingSubject.select(noise, width, height, 2, 40, zero, 0))
        val periodic = IntArray(noise.size) { noise[(it % width) % 8 + ((it / width) % 8) * width] }
        val repeat = requireNotNull(DigiscopingSubject.select(periodic, width, height, 60, 40, zero, 0))
        assertNull(repeat.locate(periodic, repeat.position))
        val selected = requireNotNull(DigiscopingSubject.select(noise, width, height, 60, 40, zero, 0))
        selected.observe(ImageShift(75f, 40f), 1, true)
        assertFalse(selected.leavingFrame(1, 0.1f, turning = false))
        assertFalse(selected.leavingFrame(10, 0.1f, turning = true))
        assertTrue(selected.leavingFrame(170, 0.1f, turning = true))
    }

    @Test fun fineDetailKeepsItsLockWhenItSettlesBetweenAnalysisPixels() {
        val correction = PreviewCorrection(3.5)
        val target = requireNotNull(DigiscopingSubject.select(noise, width, height, 67, 55, correction.offset, 0))
        val gate = SteadyShutter()
        gate.arm(0, subject = true)
        // A half-pixel translation along both axes averages four noisy source pixels.
        val settled = IntArray(noise.size) { i ->
            val x = i % width
            val y = i / width
            if (x < 2 || y < 2) noise[i]
            else (noise[i - width - 1] + noise[i - width - 2] + noise[i - 2 * width - 1] + noise[i - 2 * width - 2]) / 4
        }
        for (n in 1..8) {
            val match = requireNotNull(target.locate(settled, target.position))
            assertEquals(68.5f, match.x, 0.8f)
            assertEquals(56.5f, match.y, 0.8f)
            gate.sample(n * 40L, target.observe(match, n * 40L, true), 40, 12f)
        }
        assertEquals(ShutterState.CAPTURING, gate.state)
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
