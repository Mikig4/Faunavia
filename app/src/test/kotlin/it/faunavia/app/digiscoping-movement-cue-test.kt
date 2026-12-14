package it.faunavia.app

import kotlin.random.Random
import org.junit.Assert.*
import org.junit.Test

class DigiscopingMovementCueTest {
    private val width = 144
    private val height = 108
    private val cue = MovementCue()
    private val zero = ImageShift(0f, 0f)
    private val texture = Random(839).let { r -> IntArray(width * height) { r.nextInt(82, 176) } }

    private fun translated(dx: Int) = IntArray(texture.size) { texture[(it - dx + texture.size) % texture.size] }

    private fun spot(frame: IntArray, cx: Int, cy: Int = 44, value: Int = 38) {
        for (dy in -2..2) for (dx in -2..2) {
            if (dx * dx + dy * dy <= 5) frame[(cy + dy) * width + cx + dx] = value
        }
    }

    private fun update(n: Int, frame: IntArray, shift: ImageShift? = zero) =
        cue.update(frame, width, height, shift, n * 33L)

    private fun moving(x: Int, camera: Int = 0) = translated(camera).also { spot(it, x + camera) }
    private fun remember(at: Long, x: Int, camera: Int = 0, shift: ImageShift? = zero, degrees: Int = 0) =
        cue.remember(moving(x, camera), width, height, shift, at, degrees)

    private fun headTurn(): MovementHint {
        assertNull(remember(0, 60))
        assertNull(remember(33, 62))
        return requireNotNull(remember(66, 64))
    }

    @Test fun briefHeadTurnFadesAfterTheAnimalFreezesAndNeverRenewsItself() {
        val hit = headTurn()
        assertEquals(66L, hit.at)
        assertTrue(hit.fresh(80))
        assertFalse(hit.fresh(300))
        assertEquals(1f, hit.alpha(80), 0f)
        assertTrue(hit.alpha(1066) > hit.alpha(2066))
        assertTrue(hit.alpha(2565) > 0)
        assertEquals(0f, hit.alpha(2566), 0f)
        for (t in 166L..2466L step 100) assertEquals(hit, remember(t, 64))
        assertNull(remember(2566, 64))
    }

    @Test fun frozenLocationFollowsCameraJitterButNeverSurvivesPanOrRotation() {
        val first = headTurn()
        val shifted = requireNotNull(remember(99, 64, 2, ImageShift(2f, 0f)))
        assertEquals(first.point.x + 2f / width, shifted.point.x, .00001f)
        assertEquals(first.at, shifted.at)
        assertNull(remember(132, 64, 4, ImageShift(2f, 0f)))
        assertNull(remember(165, 64, 4))
        cue.reset()
        headTurn()
        assertNull(remember(99, 64, degrees = 90))
        assertNull(remember(132, 64, degrees = 90))
    }

    @Test fun oscillatingLeafCannotLeaveALingeringHintAndDifferentSitesRemainUsable() {
        for (n in 0..18) assertNull(remember(40L * n, 60 + (n % 2) * 2))
        assertNull(remember(760, 60))
        for (n in 0..4) remember(800L + 40 * n, 95 + n * 2)
        val next = requireNotNull(remember(1000, 103))
        assertEquals(103f, next.point.x * width, 3f)
    }

    @Test fun unregisteredSamplesOnlyBridgeABriefStillViewAndNeverAuthorizeNewMotion() {
        val hit = headTurn()
        assertEquals(hit, remember(99, 64, shift = null))
        assertEquals(hit, remember(132, 64))
        assertNull(cue.remember(IntArray(texture.size) { 90 }, width, height, null, 165, 0))
        cue.reset()
        headTurn()
        assertNull(remember(187, 64))
        cue.reset()
        headTurn()
        assertNull(remember(99, 64, shift = ImageShift(Float.NaN, 0f)))
    }

    @Test fun exposureJumpDiffuseMotionAndExplicitResetRemoveTheOldSite() {
        headTurn()
        val brighter = moving(64).also { for (i in it.indices) it[i] += 18 }
        assertNull(cue.remember(brighter, width, height, zero, 99, 0))
        cue.reset()
        headTurn()
        val branches = moving(64).also { for (x in 32..112 step 20) spot(it, x, 70) }
        assertNull(cue.remember(branches, width, height, zero, 99, 0))
        cue.reset()
        headTurn()
        cue.reset()
        assertNull(remember(99, 64))
    }

    @Test fun requiresConsistentLocalMotionDespiteHandShakeAndReusedInput() {
        val buffer = IntArray(texture.size)
        var previous = 0
        for (n in 0..8) {
            val shift = n % 2 * 2
            translated(shift).copyInto(buffer)
            spot(buffer, 64 + n + shift)
            val hint = update(n, buffer, ImageShift((shift - previous).toFloat(), 0f))
            if (n < 3) assertNull(hint) else {
                assertNotNull("No cue at frame $n", hint)
                assertEquals(64f + n + shift, hint!!.x * width, 2f)
                assertEquals(44f, hint.y * height, 2f)
            }
            previous = shift
        }
        assertNull(update(9, buffer))
    }

    @Test fun compensatedSubpixelMotionAndDeliberatePansGiveNoHint() {
        val half = IntArray(texture.size) { (texture[it] + texture[(it - 1 + texture.size) % texture.size]) / 2 }
        for (n in 0..12) {
            val phase = n % 2
            assertNull(update(n, if (phase == 0) texture else half, ImageShift(phase - .5f, 0f)))
        }
        cue.reset()
        for (n in 0..9) {
            val frame = translated(2 * n)
            spot(frame, 50 + 3 * n)
            assertNull(update(n, frame, ImageShift(2f, 0f)))
        }
    }

    @Test fun diffuseFoliageNoiseExposureAndMovingEyepieceAreRejected() {
        for (mode in 0..4) {
            cue.reset()
            val random = Random(324)
            for (n in 0..10) {
                val frame = texture.copyOf()
                val delta = n % 2 * 2
                when (mode) {
                    0 -> for (x in 32..112 step 20) spot(frame, x + delta)
                    1 -> for (i in frame.indices) frame[i] += random.nextInt(-17, 18)
                    2 -> for (i in frame.indices) frame[i] += delta * 14
                    3 -> for (i in frame.indices) {
                        val x = i % width - 58 - delta
                        val y = i / width - 61
                        if (x * x + y * y > 32 * 32) frame[i] = 0
                        else if (x * x + y * y > 29 * 29) frame[i] = 238
                    }
                    4 -> if (delta > 0) spot(frame, 60, value = 220)
                }
                assertNull("Unexpected cue in mode $mode at frame $n", update(n, frame))
            }
        }
    }

    @Test fun gapsMissingRegistrationAndResetRequireNewEvidence() {
        fun frame(n: Int) = texture.copyOf().also { spot(it, 55 + n % 2 * 2) }
        for (n in 0..2) assertNull(update(n, frame(n)))
        assertNull(update(3, frame(3), null))
        assertNull(update(4, frame(4)))
        assertNull(update(5, frame(5)))
        assertNull(update(10, frame(10)))
        assertNull(update(11, frame(11)))
        assertNull(update(12, frame(12)))
        assertNotNull(update(13, frame(13)))
        cue.reset()
        assertNull(update(14, frame(14)))
        assertNull(update(15, frame(15), ImageShift(Float.NaN, 0f)))
        assertNull(update(16, IntArray(0)))
        assertNull(cue.update(IntArray(32 * 32), 32, 32, zero, 600))
    }
}
