package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class DigiscopingEyePoseTest {
    private val center = FramePoint(.5f, .5f)

    private fun bird(x: Float = 128f, y: Float = 128f, score: Float = .9f) = floatArrayOf(
        x, y, 56f, 64f, score,
        x + 12, y + 6, .8f, // beak
        x, y, .9f, // left eye
        x - 10, y, .1f, // right eye
        x, y - 10, .1f, // crown
        x - 16, y + 16, .95f,
        x + 16, y + 16, .95f,
    )

    private fun decode(vararg predictions: FloatArray, at: FramePoint = center): FramePoint? {
        val channels = FloatArray(predictions.size * 23) { predictions[it % predictions.size][it / predictions.size] }
        return birdEyePose(channels, 256, 256, 256, at)
    }

    @Test fun undoesLetterboxingInBothOrientationsIncludingFractionalPadding() {
        val landscape = requireNotNull(birdEyePose(bird(144f, 110f), 256, 1920, 1080, center))
        assertEquals(.5625f, landscape.x, .00001f)
        assertEquals(.375f, landscape.y, .00001f)
        val portrait = requireNotNull(birdEyePose(bird(140f, 112f), 256, 157, 421, center))
        assertEquals(.5f + 12f * 421 / (256 * 157), portrait.x, .00001f)
        assertEquals(.4375f, portrait.y, .00001f)
        assertNull(birdEyePose(bird(128f, 48f), 256, 1920, 1080, FramePoint(.5f, .1f)))
    }

    @Test fun requiresAVisibleEyeAndAnotherDistinctHeadLandmark() {
        assertNull(decode(bird().apply { this[10] = .54f }))
        assertNull(decode(bird().apply { this[7] = .39f }))
        assertNull(decode(bird().apply { this[5] = this[8]; this[6] = this[9] }))
        val profile = bird().apply {
            this[7] = .1f
            this[10] = .1f
            this[13] = .88f
            this[16] = .86f
        }
        assertEquals(FramePoint(118f / 256, .5f), decode(profile))
        assertEquals(center, decode(bird().apply { this[7] = .1f; this[13] = .78f }))
    }

    @Test fun rejectsWeakTinyOrInconsistentBoxesAndEyeLocations() {
        assertNull(decode(bird(score = .34f)))
        assertNull(decode(bird().apply { this[2] = 4f }))
        assertNull(decode(bird().apply { this[3] = 500f }))
        assertNull(decode(bird().apply { this[8] = 165f }))
        assertNull(decode(bird(9f), at = FramePoint(.1f, .5f)))
        assertNull(decode(bird(48f)))
        assertEquals(FramePoint(.1875f, .5f), decode(bird(48f), at = FramePoint(.19f, .5f)))
    }

    @Test fun suppressesDuplicatesButAbstainsForTwoComparableBirdsInAnyOrder() {
        val first = bird(96f)
        val duplicate = bird(98f, score = .84f)
        val second = bird(160f, score = .86f)
        val chosen = FramePoint(.375f, .5f)
        assertEquals(chosen, decode(duplicate, first))
        assertNull(decode(first, duplicate, second))
        assertNull(decode(second, duplicate, first))
        assertEquals(chosen, decode(duplicate, second, first, at = chosen))
        assertEquals(chosen, decode(first, bird(160f, score = .45f)))
    }

    @Test fun ignoresMalformedTensorsAndNonfinitePredictions() {
        assertNull(decode())
        assertNull(birdEyePose(FloatArray(24), 256, 256, 256, center))
        assertNull(birdEyePose(bird(), 256, 0, 256, center))
        assertNull(decode(bird(), at = FramePoint(.5f, Float.NaN)))
        for (index in 0..10) {
            val invalid = bird().apply { this[index] = Float.NaN }
            assertNull(decode(invalid))
            assertEquals(center, decode(invalid, bird()))
        }
    }
}
