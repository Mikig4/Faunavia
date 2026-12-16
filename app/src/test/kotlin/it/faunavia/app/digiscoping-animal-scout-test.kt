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

    @Test fun aSecondInspectionReusesOneScheduledTurnWithoutRequiringACocoClass() {
        var detections = 0
        scout(Fake { _, _ -> detections++; null }).use { subject ->
            fun sample(at: Long, request: ScanRequest? = null) {
                val zone = request?.window?.geometry(640, 480)
                val tile = if (request != null && zone != null)
                    ScanTile(request, zone, IntArray(zone.width * zone.height) { 0xffaa6677.toInt() }) else null
                now.set(at)
                assertNull(subject.update(luma, 144, 108, still, at, 0, argb, tile, inspect = true))
                subject.awaitIdle()
            }
            sample(0)
            for (at in 50L..550L step 100) sample(at)
            val first = requireNotNull(subject.nextTile(650, null))
            assertEquals(ScanWindow.FULL, first.window)
            sample(650, first)
            sample(750)
            val crop = requireNotNull(subject.takeCrop())
            subject.confirmInspection(crop.at)
            for (at in 850L..1150L step 100) sample(at)
            val grid = requireNotNull(subject.nextTile(1250, null))
            assertFalse(grid.confirmation)
            sample(1250, grid)
            for (at in 1350L..1750L step 100) sample(at)
            val repeat = requireNotNull(subject.nextTile(1850, null))
            assertTrue(repeat.confirmation)
            assertFalse(repeat.motion)
            sample(1850, repeat)
            sample(1950)
            val second = requireNotNull(subject.takeCrop())
            assertEquals(3, detections)
            assertTrue(sameSubject(crop.hint, second.hint))
            assertEquals(1200L, second.at - crop.at)
        }
    }

    @Test fun anUnboxedInspectionIsPrivateAndCancelledByAPanOrNewSubject() {
        for (inspect in listOf(false, true)) {
            scout(Fake { _, _ -> null }).use { subject ->
                fun sample(at: Long, delta: ImageShift = still) {
                    now.set(at)
                    assertNull(subject.update(luma, 144, 108, delta, at, 0, argb, inspect = inspect))
                    subject.awaitIdle()
                }
                luma.fill(90)
                sample(0)
                for (time in 50L..750L step 100) sample(time)
                assertEquals(inspect, subject.takeCrop() != null)
                assertEquals(inspect, subject.inspectionHint() != null)
                assertNull(subject.takeCrop())
                for (row in 30..85) luma.fill(210, row * 144 + 38, row * 144 + 106)
                sample(800)
                assertNull(subject.inspectionHint())
                sample(850, ImageShift(12f, 0f))
                assertNull(subject.inspectionHint())
            }
        }
    }

    @Test fun manualFocusChoosesTheTappedBirdOverTheTopDetectionAndClearsOnPan() {
        val selected = bird.copy(point = FramePoint(.81f, .52f))
        val detector = object : AnimalDetector {
            override fun close() = Unit
            override fun detect(pixels: IntArray, w: Int, h: Int, degrees: Int, color: Boolean) = bird
            override fun regions(pixels: IntArray, w: Int, h: Int, degrees: Int, color: Boolean) = listOf(bird, selected)
        }
        scout(detector).use { scout ->
            fun sample(at: Long, delta: ImageShift = still): AnimalHint? {
                now.set(at)
                val found = scout.update(luma, 144, 108, delta, at, 0, argb, inspect = true, focus = selected.point)
                scout.awaitIdle()
                return found
            }
            assertNull(sample(0))
            for (at in 50L..650L step 100) assertNull(sample(at))
            assertEquals(selected, sample(700))
            assertEquals(selected, requireNotNull(scout.takeCrop()).hint)
            assertNull(sample(800, ImageShift(12f, 0f)))
            assertNull(scout.takeCrop())
            assertNull(scout.inspectionHint())
        }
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

    @Test fun slowResultsNeedContinuousFramesAndTheOriginalPatch() {
        for (same in listOf(true, false)) {
            luma.fill(90)
            scout(Fake { _, _ -> now.addAndGet(400); bird }).use { subject ->
                subject.frame(0)
                for (time in 50L..2850L step 100) {
                    assertNull(subject.frame(time))
                    subject.awaitIdle()
                }
                if (!same) for (row in 44..65) luma.fill(210, row * 144 + 45, row * 144 + 72)
                val result = subject.frame(2950)
                if (same) {
                    assertEquals(bird, result)
                    assertNotNull(subject.takeCrop())
                } else {
                    assertNull(result)
                    assertNull(subject.takeCrop())
                }
                assertNull(subject.frame(3050, ImageShift(14f, 0f)))
            }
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

    @Test fun highResolutionConfirmationRemapsCoordinatesAndReturnsUnboostedCropOnlyOnce() {
        var local: AnimalHint? = null
        val samples = mutableListOf<Int>()
        val fake = Fake { pixels, _ ->
            samples.add(pixels.size)
            local
        }
        scout(fake).use {
            it.frame(0)
            assertNull(it.nextTile(45, frameCenter))
            it.frame(50)
            it.awaitIdle()
            for (at in 150L..550 step 100) assertNull(it.frame(at))
            assertNull(it.nextTile(649, frameCenter))
            val first = requireNotNull(it.nextTile(650, bird.point))
            assertSame(first, it.nextTile(650, bird.point))
            val raw = 0xff726354.toInt()
            fun tile(request: ScanRequest): ScanTile {
                val zone = request.window.geometry(1920, 1440)
                local = AnimalHint(FramePoint((bird.point.x * zone.fullWidth - zone.left) / zone.width,
                    (bird.point.y * zone.fullHeight - zone.top) / zone.height),
                    bird.width * zone.fullWidth / zone.width, bird.height * zone.fullHeight / zone.height, true)
                return ScanTile(request, zone, IntArray(zone.width * zone.height) { raw })
            }
            now.set(650)
            assertNull(it.update(luma, 144, 108, still, 650, 0, tile = tile(first)))
            it.awaitIdle()
            for (at in 750L..1150 step 100) assertNull(it.frame(at))
            assertNull(it.takeCrop())
            val second = requireNotNull(it.nextTile(1250, null))
            now.set(1250)
            assertNull(it.update(luma, 144, 108, still, 1250, 0, tile = tile(second)))
            it.awaitIdle()
            val found = requireNotNull(it.frame(1300))
            assertEquals(bird.point.x, found.point.x, .001f)
            assertEquals(bird.point.y, found.point.y, .001f)
            assertEquals(bird.width, found.width, .001f)
            val crop = requireNotNull(it.takeCrop())
            assertTrue(crop.width >= 128 && crop.height >= 128)
            assertEquals(1250L, crop.at)
            assertEquals(found.point.x, crop.hint.point.x, .001f)
            assertTrue(crop.argb.all { pixel -> pixel == 0xff546372.toInt() })
            assertNull(it.takeCrop())
            assertEquals(listOf(144 * 108, 320 * 320, 320 * 320), samples)
            assertNull(it.frame(1350, ImageShift(8f, 0f)))
            assertNull(it.nextTile(1400, null))
        }
    }

    @Test fun pendingTileFromOldSceneIsNeverUsedAfterResetOrWhilePanning() {
        val widths = mutableListOf<Int>()
        scout(Fake { data, _ -> widths.add(data.size); null }).use {
            it.frame(0)
            it.frame(50)
            it.awaitIdle()
            for (at in 150L..550 step 100) it.frame(at)
            val request = requireNotNull(it.nextTile(650, frameCenter))
            val geo = request.window.geometry(1280, 960)
            val old = ScanTile(request, geo, IntArray(geo.width * geo.height))
            it.frame(600, ImageShift(6f, 0f))
            assertNull(it.nextTile(650, frameCenter))
            now.set(650)
            assertNull(it.update(luma, 144, 108, still, 650, 0, argb, old))
            it.awaitIdle()
            assertEquals(listOf(luma.size, luma.size), widths)
        }
    }
}
