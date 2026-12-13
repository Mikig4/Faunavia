package it.faunavia.app

import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicLong
import org.junit.Assert.*
import org.junit.Test

class DigiscopingAnimalScoutTest {
    private val bird = AnimalHint(FramePoint(.4f, .5f), .18f, .2f, true)
    private val still = ImageShift(0f, 0f)
    private val now = AtomicLong()
    private val luma = IntArray(144 * 108) { 90 }
    private val argb = IntArray(144 * 108) { 0xff7f1234.toInt() }

    private class Fake(private val run: (IntArray, Boolean) -> AnimalHint?) : AnimalDetector {
        val closed = CountDownLatch(1)
        override fun close() = closed.countDown()
        override fun detect(pixels: IntArray, w: Int, h: Int, degrees: Int, color: Boolean) = run(pixels, color)
    }

    private fun scout(detector: AnimalDetector) = AnimalScout({ detector }, { fail("Detector failed") }, now::get, {})

    private fun AnimalScout.frame(at: Long, scene: ImageShift? = still, color: IntArray? = argb): AnimalHint? {
        now.set(at)
        return update(luma, 144, 108, scene, at, 0, color)
    }

    private fun AnimalScout.awaitIdle() {
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(3)
        while (!wantsColor(Long.MAX_VALUE - 1) && System.nanoTime() < deadline) Thread.sleep(1)
        assertTrue("worker remained busy", wantsColor(Long.MAX_VALUE - 1))
    }

    @Test fun requiresConsistentBoxesThenCompensatesMovementAndClearsOnPan() {
        val detector = Fake { _, _ -> bird }
        scout(detector).use {
            assertNull(it.frame(0))
            assertNull(it.frame(50))
            it.awaitIdle()
            assertFalse(it.wantsColor(649))
            for (at in 150L..650L step 100) assertNull(it.frame(at))
            it.awaitIdle()
            val found = requireNotNull(it.frame(700, ImageShift(1f, 0f)))
            assertEquals(.4f + 1f / 144, found.point.x, .0001f)
            assertEquals(.5f, found.point.y, .0001f)
            assertEquals(found, it.frame(750, null))
            assertNull(it.frame(800, ImageShift(12f, 0f)))
            assertNull(it.frame(850))
        }
        assertTrue(detector.closed.await(2, TimeUnit.SECONDS))
    }

    @Test fun conflictingCandidatesAndShortLivedResultsDoNotPersistIntoANewScene() {
        val scans = listOf(bird, bird.copy(bird = false), bird.copy(point = FramePoint(.8f, .25f)), bird, bird, null)
        var calls = 0
        scout(Fake { _, _ -> scans[calls++] }).use {
            it.frame(0)
            for (i in scans.indices) {
                val at = 50L + 600 * i
                it.frame(at)
                it.awaitIdle()
                for (offset in 100..500 step 100) {
                    val hint = it.frame(at + offset)
                    if (i < 4) assertNull(hint) else assertEquals(bird, hint)
                }
            }
            assertNull(it.frame(3601))
            it.awaitIdle()
            assertEquals(scans.size, calls)
        }
    }

    @Test fun waitsOneFrameForColorThenUsesLumaIfNecessary() {
        val inputs = mutableListOf<Pair<Int, Boolean>>()
        scout(Fake { pixels, color -> inputs.add(pixels[0] to color); bird }).use {
            it.frame(0)
            it.frame(50, color = null)
            assertTrue(it.wantsColor(100))
            it.frame(100, color = null)
            it.awaitIdle()
            for (at in 200L..700L step 100) it.frame(at, color = null)
            it.frame(750)
            it.awaitIdle()
            assertEquals(listOf(90 to false, argb[0] to true), inputs)
            assertEquals(bird, it.frame(800))
            luma.fill(10)
            assertNull(it.frame(850, null))
        }
    }

    @Test fun noQueuedFramesNoBufferAliasingAndNoStaleResultAfterReset() {
        val entered = CountDownLatch(1)
        val release = CountDownLatch(1)
        var calls = 0
        var pixel = 0
        val detector = Fake { pixels, _ ->
            calls++
            entered.countDown()
            release.await(3, TimeUnit.SECONDS)
            pixel = pixels[0]
            bird
        }
        scout(detector).use {
            it.frame(0)
            it.frame(50)
            assertTrue(entered.await(2, TimeUnit.SECONDS))
            val original = argb[0]
            argb.fill(0)
            for (at in 51L..130L) assertNull(it.frame(at))
            assertFalse(it.wantsColor(1000))
            it.reset()
            release.countDown()
            it.awaitIdle()
            assertEquals(1, calls)
            assertEquals(original, pixel)
            for (at in 150L..650L step 100) assertNull(it.frame(at))
            it.awaitIdle()
            assertEquals(2, calls)
            assertNull(it.frame(700))
        }
    }

    @Test fun slowDetectionIsDiscardedAndReducesTheFrequency() {
        scout(Fake { _, _ -> now.addAndGet(400); bird }).use {
            it.frame(0)
            it.frame(50)
            it.awaitIdle()
            assertFalse(it.wantsColor(2849))
            assertTrue(it.wantsColor(2850))
            assertNull(it.frame(450))
        }
    }

    @Test fun missesEnableLocalContrastAndConfirmationUsesTheSameProcessing() {
        argb.fill(0xff606060.toInt())
        argb[0] = 0xff767676.toInt()
        val values = mutableListOf<Int>()
        scout(Fake { pixels, _ ->
            values.add(pixels[0] and 255)
            bird.takeIf { values.last() > 120 }
        }).use {
            it.frame(0)
            for (at in 50L..1250L step 100) {
                assertNull(it.frame(at))
                it.awaitIdle()
            }
            assertEquals(bird, it.frame(1300))
            assertEquals(listOf(118, 140, 140), values)
            assertEquals(118, argb[0] and 255)
        }
    }

    @Test fun loadFailureDisablesOnlyThisWorker() {
        val failed = CountDownLatch(1)
        AnimalScout({ throw UnsatisfiedLinkError("test") }, failed::countDown, now::get, {}).use {
            it.frame(0)
            it.frame(50)
            assertTrue(failed.await(2, TimeUnit.SECONDS))
            assertFalse(it.wantsColor(9999))
            assertNull(it.frame(100))
        }
    }

    @Test fun aHumanOrMalformedOrPaddedPredictionIsNotAnAnimal() {
        val head = AnimalHead(16, "scores", "boxes")
        val cell = head.size * 12 + 10
        fun detect() = animalRegion(listOf(head), 144, 108, 0)
        head.scores.put(14, .99f) // Entirely above the letterboxed image.
        for (i in 0 until 32) head.boxes.put(i, if (i % 8 == 1) 10f else 0f)
        head.scores.put(cell * 80 + 14, .63f)
        head.scores.put(cell * 80, .83f)
        assertNull(detect())
        head.scores.put(cell * 80, .2f)
        val visible = requireNotNull(detect())
        assertTrue(visible.bird)
        assertEquals(168f / 416, visible.point.x, .001f)
        head.scores.put(cell * 80 + 16, .85f)
        assertFalse(requireNotNull(detect()).bird)
        head.boxes.put(cell * 32, Float.NaN)
        assertNull(detect())
    }
}
