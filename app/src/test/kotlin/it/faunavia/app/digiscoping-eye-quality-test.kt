package it.faunavia.app

import kotlin.random.Random
import org.junit.Assert.*
import org.junit.Test

class DigiscopingEyeQualityTest {
    private val size = 64
    private val gate = EyeClarity()

    private fun crop(value: (Int, Int) -> Int) = IntArray(size * size) { value(it % size - 32, it / size - 32) }

    private val eye = crop { x, y ->
        when {
            (x + 2) * (x + 2) + (y + 2) * (y + 2) <= 2 -> 217
            x * x + y * y <= 49 -> 32
            x * x + y * y < 100 -> 155
            else -> 93
        }
    }

    private fun quality(pixels: IntArray) = eyeSharpness(pixels, size, size, 32f, 32f, 18f)

    private fun blur(input: IntArray, passes: Int): IntArray {
        var image = input
        repeat(passes) {
            for (step in listOf(1, size)) {
                image = IntArray(image.size) { i ->
                    if (i < step || i >= image.size - step) image[i] else
                        (image[i - step] + image[i] * 2 + image[i + step] + 2) / 4
                }
            }
        }
        return image
    }

    private fun noisy(pixels: IntArray, amplitude: Int, seed: Int): IntArray {
        val random = Random(seed)
        return IntArray(pixels.size) { (pixels[it] + random.nextInt(-amplitude, amplitude + 1)).coerceIn(0, 255) }
    }

    @Test fun opticalScoreFallsProgressivelyWithDefocusAndIgnoresBrightnessOffset() {
        val scores = listOf(0, 1, 2, 4, 8, 16).map { quality(blur(eye, it)) }
        assertTrue(scores.toString(), scores.all { it in 0f..1f })
        assertTrue(scores.toString(), scores.zipWithNext().all { (a, b) -> a > b })
        assertTrue(scores.first() >= EyeClarity.MIN_QUALITY)
        assertTrue(scores[4] < EyeClarity.MIN_QUALITY)
        assertEquals(scores.first(), quality(IntArray(eye.size) { eye[it] + 20 }), .001f)
    }

    @Test fun rejectsMotionBlurEvenWithCrispEdgesPerpendicularToMovement() {
        val moved = IntArray(eye.size) { i ->
            if (i < 5 || i >= eye.size - 5) eye[i] else (-5..5).sumOf { eye[i + it] } / 11
        }
        assertTrue(quality(moved) < EyeClarity.MIN_QUALITY)
    }

    @Test fun noiseCannotRescueDefocusOrAnEmptyField() {
        val soft = blur(eye, 10)
        val flat = IntArray(eye.size) { 127 }
        repeat(12) {
            assertTrue(quality(noisy(eye, 20, it)) >= EyeClarity.MIN_QUALITY)
            assertTrue(quality(noisy(soft, 20, it)) < EyeClarity.MIN_QUALITY)
            assertTrue(quality(noisy(flat, 85, it)) < EyeClarity.MIN_QUALITY)
        }
    }

    @Test fun ignoresHotPixelRimBranchAndSharpTextureOutsideTheEye() {
        val invalid = listOf(
            crop { _, _ -> 100 },
            crop { x, y -> if (x == 0 && y == 0) 240 else 22 },
            crop { x, y -> if ((x + 42) * (x + 42) + y * y > 42 * 42) 0 else 175 },
            crop { x, y -> if (5 * x + 4 * y in -5..5) 230 else 25 },
            crop { x, y -> if (x * x + y * y < 21 * 21) 98 else (x * y) and 255 },
        )
        for (frame in invalid) assertTrue(quality(frame) < EyeClarity.MIN_QUALITY)
        assertEquals(0f, quality(eye.copyOf(42)), 0f)
        assertEquals(0f, eyeSharpness(eye, size, size, 14f, 32f, 18f), 0f)
        assertEquals(0f, eyeSharpness(eye, size, size, Float.NaN, 32f, 18f), 0f)
    }

    @Test fun requiresDistinctRecentSamplesFromTheSameEyeAfterEveryLoss() {
        assertFalse(gate.observe(1, 0, .8f))
        assertTrue(gate.observe(1, 33, .8f))
        assertFalse(gate.observe(1, 66, 0f))
        assertFalse(gate.observe(1, 99, .8f))
        assertTrue(gate.observe(1, 132, .8f))
        assertFalse(gate.observe(2, 165, .8f))
        assertFalse(gate.observe(2, 165, .8f))
        assertFalse(gate.observe(2, 198, .8f))
        assertTrue(gate.observe(2, 231, .8f))
        assertFalse(gate.observe(2, 231 + EyeClarity.MAX_GAP_MS + 1, .8f))
        assertTrue(gate.observe(2, 420, .8f))
        assertFalse(gate.observe(2, 453, Float.NaN))
        assertFalse(gate.observe(2, 486, .8f))
        assertTrue(gate.observe(2, 519, .8f))
        gate.reset()
        assertFalse(gate.observe(2, 552, .8f))
    }

    @Test fun hysteresisRespectsBothTheRecentPeakAndAbsoluteFloor() {
        assertFalse(gate.observe(1, 10, .9f))
        assertFalse(gate.observe(1, 50, .76f))
        assertFalse(gate.observe(1, 90, .9f))
        assertTrue(gate.observe(1, 130, .9f))
        assertTrue(gate.observe(1, 170, .76f))
        assertFalse(gate.observe(1, 210, .65f))
        for (i in 1..30) gate.observe(1, 210L + i * 40, .65f)
        assertTrue(gate.observe(1, 1450, .65f))
        assertFalse(gate.observe(1, 1490, EyeClarity.MIN_QUALITY - .001f))
        assertFalse(gate.observe(1, 1530, .7f))
    }
}
