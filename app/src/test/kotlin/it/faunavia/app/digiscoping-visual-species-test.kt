package it.faunavia.app

import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicInteger
import java.util.concurrent.atomic.AtomicLong
import org.junit.Assert.*
import org.junit.Test

class DigiscopingVisualSpeciesTest {
    private val hint = AnimalHint(frameCenter, .2f, .15f, true)
    private val clock = AtomicLong(100)
    private fun crop(
        width: Int = 40, height: Int = 28, degrees: Int = 0, at: Long = clock.get(), bird: Boolean = true,
    ) = AnimalCrop(IntArray(width * height) { if (it % 2 == 0) -1 else -0x1000000 },
        width, height, degrees, at, hint.copy(bird = bird))

    @Test fun rgbNormalisationAndRotationAgreeForANonSquareCrop() {
        val width = 32
        val height = 28
        val original = crop(width, height)
        val rotated = crop(height, width, degrees = 90)
        for (y in 0 until height) for (x in 0 until width) {
            val color = (x shl 16) or (y shl 8) or 255
            original.argb[y * width + x] = color
            rotated.argb[x * height + height - 1 - y] = color
        }
        val upright = FloatArray(3 * 256 * 256)
        val output = FloatArray(upright.size)
        speciesInput(original, upright)
        speciesInput(rotated, output)
        assertArrayEquals(upright, output, .00001f)
        assertEquals(-.5248f / .2135f, upright[0], .00001f)
        assertEquals(-.5372f / .2103f, upright[256 * 256], .00001f)
        assertEquals((1 - .5086f) / .2622f, upright[2 * 256 * 256], .00001f)
    }

    @Test fun unknownNonFiniteAndDiffusePredictionsAreSuppressed() {
        val labels = listOf("Pica pica" to "Gazza", null)
        assertTrue(speciesScores(floatArrayOf(1f, 2f), labels).isEmpty())
        assertTrue(speciesScores(floatArrayOf(2f, 2f), labels).isEmpty())
        assertTrue(speciesScores(floatArrayOf(Float.POSITIVE_INFINITY, 2f), labels).isEmpty())
        assertTrue(speciesScores(floatArrayOf(2f, Float.NaN), labels).isEmpty())
        assertTrue(speciesScores(floatArrayOf(), labels).isEmpty())
        assertTrue(speciesScores(FloatArray(707), List(707) { "sp$it" to "bird$it" }).isEmpty())
    }

    @Test fun pigeonClassesCombineWithoutRedistributingTheUnknownMass() {
        val pigeon = "Columba livia" to "Piccione selvatico"
        val labels = listOf(pigeon, null, pigeon, "Pica pica" to "Gazza")
        val guesses = speciesScores(FloatArray(4) { 1000f }, labels)
        assertEquals(listOf("Columba livia", "Pica pica"), guesses.map { it.scientific })
        assertEquals(.5f, guesses[0].score, .00001f)
        assertEquals(.25f, guesses[1].score, .00001f)
    }

    @Test fun atMostEightCandidatesAndOriginalScoresReachTheFusionStage() {
        val labels = List(12) { "sp$it" to "bird$it" }
        val guesses = speciesScores(FloatArray(12) { it * .2f }, labels)
        assertEquals(8, guesses.size)
        assertEquals("sp11", guesses.first().scientific)
        assertTrue(guesses.zipWithNext().all { it.first.score > it.second.score })
        assertTrue(guesses.sumOf { it.score.toDouble() } < 1.0)
    }

    private class Fake(private val run: (AnimalCrop) -> Unit) : VisualClassifier {
        val closed = CountDownLatch(1)
        override fun close() = closed.countDown()
        override fun classify(crop: AnimalCrop): List<VisualGuess> {
            run(crop)
            return listOf(VisualGuess("Pica pica", "Gazza", .8f))
        }
    }

    private fun worker(model: VisualClassifier) = SpeciesWorker({ model }, { fail("Unavailable") }, clock::get, {})

    @Test fun noQueueWhileBusyAndPanInvalidatesAnInferenceInFlight() {
        val entered = CountDownLatch(1)
        val release = CountDownLatch(1)
        val runs = AtomicInteger()
        val published = AtomicInteger()
        val model = Fake {
            runs.incrementAndGet()
            entered.countDown()
            release.await(3, TimeUnit.SECONDS)
        }
        worker(model).use {
            it.offer(crop()) { published.incrementAndGet() }
            assertTrue(entered.await(2, TimeUnit.SECONDS))
            repeat(50) { _ -> it.offer(crop()) { published.incrementAndGet() } }
            it.reset()
            release.countDown()
        }
        assertTrue(model.closed.await(2, TimeUnit.SECONDS))
        assertEquals(1, runs.get())
        assertEquals(0, published.get())
    }

    @Test fun freshPredictionCarriesTheOriginalTimeAndBlockedInputsCannotLoadTheModel() {
        val loaded = AtomicInteger()
        val result = CountDownLatch(1)
        val model = Fake { clock.addAndGet(150) }
        SpeciesWorker({ loaded.incrementAndGet(); model }, { fail("Unavailable") }, clock::get, {}).use { worker ->
            for (bad in listOf(crop(bird = false), crop(degrees = 11), crop(width = 10),
                crop(at = 120), crop(at = -1))) worker.offer(bad) { fail("Unusable input") }
            assertEquals(0, loaded.get())
            val readings = mutableListOf<VisualReading>()
            worker.offer(crop(at = 40)) { readings += it; result.countDown() }
            assertTrue(result.await(2, TimeUnit.SECONDS))
            assertEquals(40L, readings.single().at)
            assertEquals(hint, readings.single().hint)
            assertEquals("Pica pica", readings.single().guesses.first().scientific)
        }
        assertTrue(model.closed.await(2, TimeUnit.SECONDS))
    }

    @Test fun globalWorkerAcceptsMammalCropsAndThrottlesWithoutBacklog() {
        val calls = AtomicInteger()
        val done = CountDownLatch(1)
        val model = Fake { calls.incrementAndGet(); clock.addAndGet(300) }
        SpeciesWorker({ model }, { fail("unexpected failure") }, clock::get, {}, worldwide = true).use { worker ->
            worker.offer(crop(bird = false)) { done.countDown() }
            assertTrue(done.await(2, TimeUnit.SECONDS))
            repeat(40) { worker.offer(crop(bird = false)) { fail("not due") } }
        }
        assertTrue(model.closed.await(2, TimeUnit.SECONDS))
        assertEquals(1, calls.get())
    }

    @Test fun unavailableModelIsReportedOnceAndNoFurtherAttemptsAreQueued() {
        val notices = AtomicInteger()
        val failed = CountDownLatch(1)
        SpeciesWorker({ error("Broken model") }, { notices.incrementAndGet(); failed.countDown() },
            clock::get, {}).use { worker ->
            worker.offer(crop()) { fail("Unexpected prediction") }
            assertTrue(failed.await(2, TimeUnit.SECONDS))
            clock.set(8000)
            worker.offer(crop()) { fail("Unexpected retry") }
        }
        assertEquals(1, notices.get())
    }
}
