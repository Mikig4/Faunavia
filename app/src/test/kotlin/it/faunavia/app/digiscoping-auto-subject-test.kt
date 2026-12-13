package it.faunavia.app

import kotlin.math.abs
import kotlin.random.Random
import org.junit.Assert.*
import org.junit.Test

class DigiscopingAutoSubjectTest {
    private val width = 144
    private val height = 108
    private val zero = ImageShift(0f, 0f)
    private val center = FramePoint(45f / width, 65f / height)
    private val texture = Random(956).let { r -> IntArray(width * height) { r.nextInt(35, 218) } }

    private fun auto(frame: IntArray) = DigiscopingSubject.autoSelect(frame, width, height, center, zero, 100)

    private fun ocular() = IntArray(width * height) {
        val dx = it % width - 45
        val dy = it / width - 65
        when {
            dx * dx + dy * dy > 22 * 22 -> 0
            dx * dx + dy * dy > 19 * 19 -> 215
            else -> 132
        }
    }

    @Test fun prefersACompactDetailByTheOffCentreFieldAndNeedsNewFramesBeforeMeasuringMotion() {
        val scene = ocular()
        for (y in 55..75) for (x in 35..55) {
            if ((x - 48) * (x - 48) + (y - 63) * (y - 63) <= 4) scene[y * width + x] = 22
            if (x < 40) scene[y * width + x] = texture[y * width + x]
        }
        val target = requireNotNull(auto(scene))
        assertEquals(48f, target.position.x, 2f)
        assertEquals(63f, target.position.y, 2f)
        assertFalse(target.confirmed)
        assertEquals(550L, target.expiresAt)
        val match = requireNotNull(target.locate(scene, target.position))
        assertNull(target.observe(match, 140, true))
        assertTrue(target.confirmed)
        assertNotNull(target.observe(match, 180, true))
    }

    @Test fun rejectsTheRimAnIsolatedEdgeAndAmbiguousRepeatedDetails() {
        assertNull(auto(ocular()))
        assertNull(auto(IntArray(width * height) { if (it % width < 45) 50 else 200 }))
        assertNull(auto(IntArray(width * height) { texture[(it % width) % 8 + ((it / width) % 8) * width] }))
        assertNull(auto(IntArray(width * height)))
    }

    @Test fun followsThreeSurvivingPartsAcrossACoveredCentreAndResetsAfterDisappearance() {
        val source = IntArray(width * height) { 140 }
        fun bird(dx: Int, dy: Int, covered: Boolean) = source.copyOf().also { frame ->
            for (y in -10..10) for (x in -10..10) {
                val occluded = covered && ((abs(x) <= 3 && abs(y) <= 3) || (x < -1 && y > 1))
                frame[(65 + y + dy) * width + 45 + x + dx] =
                    if (occluded) 25 else texture[(65 + y) * width + 45 + x]
            }
        }
        val initial = bird(0, 0, false)
        val target = requireNotNull(DigiscopingSubject.select(initial, width, height, 45, 65, zero, 100))
        target.observe(target.locate(initial, target.position), 140, true)
        val match = requireNotNull(target.locate(bird(9, -4, true), target.position))
        assertEquals(54f, match.x, .5f)
        assertEquals(61f, match.y, .5f)
        assertNotNull(target.observe(match, 180, true))
        assertNull(target.observe(target.locate(source, target.position), 220, true))
        assertFalse(target.confirmed)
        val recovered = requireNotNull(target.locate(bird(-2, 1, false), target.position))
        assertEquals(43f, recovered.x, .5f)
        assertEquals(66f, recovered.y, .5f)
        assertNull(target.observe(recovered, 260, true))
    }

    @Test fun twoUncoveredCornersCannotConfirmAMissingCentre() {
        val target = requireNotNull(auto(texture))
        val half = texture.copyOf()
        for (i in half.indices) if (i / width >= target.position.y - 1) half[i] = 22
        assertNull(target.locate(half, target.position))
    }

    @Test fun aSmallDarkMarkMovesIndependentlyOfTheDetailedBackground() {
        fun marked(dx: Int) = texture.copyOf().also { frame ->
            for (y in -2..2) for (x in -2..2) {
                if (x * x + y * y <= 4) frame[(65 + y) * width + 45 + x + dx] = 8
            }
        }
        val target = requireNotNull(auto(marked(0)))
        assertEquals(45f, target.position.x, 1f)
        assertEquals(65f, target.position.y, 1f)
        val moved = requireNotNull(target.locate(marked(10), target.position))
        assertEquals(55f, moved.x, 1f)
        assertEquals(65f, moved.y, 1f)
        assertNull(target.locate(texture, moved))
    }
}
