package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class DigiscopingScanTileTest {
    @Test fun sixOverlappingViewsCoverEachOrientationAndRefreshTheWideView() {
        for ((w, h) in listOf(1920 to 1440, 1080 to 1920, 1440 to 1440, 640 to 480)) {
            val path = ScanPath()
            val pass = List(9) { path.next(w, h, null) }
            assertEquals(3, pass.count { it == ScanWindow.FULL })
            val tiles = pass.filter { it != ScanWindow.FULL }.map { it.geometry(w, h) }
            assertEquals(6, tiles.distinct().size)
            assertTrue(tiles.all { maxOf(it.width, it.height) in 260..320 && it.width > 144 && it.height > 144 })
            // Even a small bounding box centred on a seam should fit completely inside one tile.
            for (row in 4..96) for (col in 4..96) {
                val covered = tiles.any {
                    it.left <= it.fullWidth * (col - 4) / 100f && it.top <= it.fullHeight * (row - 4) / 100f &&
                        it.left + it.width >= it.fullWidth * (col + 4) / 100f &&
                        it.top + it.height >= it.fullHeight * (row + 4) / 100f
                }
                assertTrue("Missing coverage at $col, $row for $w x $h", covered)
            }
            val repeated = pass + List(9) { path.next(w, h, null) }
            for (window in pass.distinct()) {
                // Both enhancement states must reach every region, even on a static tripod.
                assertEquals(setOf(0, 1), repeated.indices.filter { repeated[it] == window }.map { it % 2 }.toSet())
            }
        }
    }

    @Test fun movementGetsPriorityAndCannotStarveTheGrid() {
        val path = ScanPath()
        val left = FramePoint(.11f, .05f)
        val right = FramePoint(.90f, .95f)
        val initial = path.next(144, 108, left)
        assertEquals(left, initial.center)
        val edge = initial.geometry(1280, 960)
        assertEquals(0, edge.left)
        assertEquals(0, edge.top)
        val expected = ScanPath()
        assertEquals(expected.next(144, 108, null), path.next(144, 108, right))
        assertEquals(right, path.next(144, 108, right).center)
        assertEquals(expected.next(144, 108, null), path.next(144, 108, right))
        path.reset()
        assertEquals(initial, path.next(144, 108, left))
    }

    @Test fun restoredBoxUsesRoundedViewportAndNativeViewportStopsAtSensorResolution() {
        val window = ScanWindow.around(FramePoint(.94f, .96f), .18f, 144, 108)
        val region = window.geometry(640, 480)
        assertEquals(640, region.fullWidth)
        assertEquals(480, region.fullHeight)
        assertEquals(115, region.width)
        assertEquals(115, region.height)
        assertEquals(525, region.left)
        assertEquals(365, region.top)
        val actual = region.restore(AnimalHint(FramePoint(.2f, .8f), .4f, .3f, true))
        assertEquals((525f + 23) / 640, actual.point.x, .00001f)
        assertEquals((365f + 92) / 480, actual.point.y, .00001f)
        assertEquals(46f / 640, actual.width, .00001f)
        assertEquals(34.5f / 480, actual.height, .00001f)
        assertTrue(actual.bird)
    }

    @Test fun paddedCropPreservesColourAndOrientationEvenWhenClipped() {
        val window = ScanWindow.FULL
        val tile = ScanTile(ScanRequest(window, 0, 0), window.geometry(16, 8),
            IntArray(16 * 8) { 0xff123400.toInt() or it })
        val pixels = tile.argb()
        assertEquals(0xff003412.toInt(), pixels[0])
        assertEquals(0xff7f3412.toInt(), pixels[127])
        val box = AnimalHint(FramePoint(.9f, .8f), .2f, .4f, true)
        val crop = requireNotNull(animalCrop(pixels, 16, 8, 270, 130, box, box))
        assertEquals(270, crop.degrees)
        assertEquals(130L, crop.at)
        assertEquals(4, crop.width)
        assertEquals(4, crop.height)
        assertEquals(pixels[76], crop.argb[0])
        assertEquals(pixels.last(), crop.argb.last())
        pixels.fill(0)
        assertNotEquals(0, crop.argb.last())
    }
}
