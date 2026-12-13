package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class DigiscopingEyeSubjectTest {
    private val width = 144
    private val height = 108

    private fun point(x: Int, y: Int) = FramePoint(x.toFloat() / width, y.toFloat() / height)

    private fun frame(x: Int, y: Int, background: Int = 154, pupil: Int = 8): IntArray =
        IntArray(width * height) { i ->
            val dx = i % width - x
            val dy = i / width - y
            if (dx * dx + dy * dy <= 4) pupil else background
        }

    private fun eye(pixels: IntArray, point: FramePoint = point(39, 61)) =
        DigiscopingSubject.selectEye(pixels, width, height, point, 100)

    @Test fun refinesAnOffCentreLandmarkAndWaitsForFreshMatches() {
        val selected = requireNotNull(eye(frame(41, 61)))
        assertEquals(41f, selected.position.x, 1f)
        assertEquals(61f, selected.position.y, 1f)
        assertFalse(selected.confirmed)
        assertEquals(550L, selected.expiresAt)
        val first = requireNotNull(selected.locate(frame(47, 58), selected.position))
        assertEquals(6f, first.x - selected.position.x, .5f)
        assertEquals(-3f, first.y - selected.position.y, .5f)
        assertNull(selected.observe(first, 133, true))
        assertTrue(selected.confirmed)
        assertEquals(583L, selected.expiresAt)
        val next = requireNotNull(selected.locate(frame(49, 58), selected.position))
        assertEquals(2f, requireNotNull(selected.observe(next, 166, true)).x, .5f)
        assertNull(selected.locate(IntArray(width * height) { 154 }, selected.position))
    }

    @Test fun canHoldABrightHighlightOnDarkPlumage() {
        val selected = requireNotNull(eye(frame(39, 61, background = 45, pupil = 207)))
        val moved = requireNotNull(selected.locate(frame(36, 57, background = 45, pupil = 207), selected.position))
        assertEquals(36f, moved.x, .5f)
        assertEquals(57f, moved.y, .5f)
    }

    @Test fun declinesDistantTextureRimSingleEdgeAndDuplicatePupils() {
        assertNull(eye(frame(47, 61)))
        assertNull(eye(IntArray(width * height) { if (it % width > 39) 180 else 45 }))
        val duplicated = frame(39, 61)
        val other = frame(52, 61)
        for (i in duplicated.indices) duplicated[i] = minOf(duplicated[i], other[i])
        assertNull(eye(duplicated))
        val edge = frame(39, 61)
        for (i in edge.indices) if (i % width < 35) edge[i] = 0
        assertNull(eye(edge))
        val selected = requireNotNull(eye(frame(39, 61)))
        assertNull(selected.locate(edge, selected.position))
    }

    @Test fun rejectsInvalidCoordinatesAndTruncatedBuffers() {
        val pixels = frame(39, 61)
        assertNull(eye(pixels, FramePoint(Float.NaN, .5f)))
        assertNull(eye(pixels, FramePoint(.4f, 1.1f)))
        assertNull(eye(pixels.copyOf(pixels.size - 1)))
        assertNull(eye(frame(5, 5), point(5, 5)))
        assertNull(DigiscopingSubject.selectEye(IntArray(0), Int.MAX_VALUE, height, point(39, 61), 100))
    }
}
