package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class WorldSpeciesTest {
    private val fox = VisualGuess("Vulpes vulpes", "Volpe rossa", .8f, "Mammalia")
    private val lion = VisualGuess("Panthera leo", "Leone", .65f, "Mammalia")
    private val insect = VisualGuess("Danaus plexippus", "Farfalla monarca", .81f, "Insecta")
    private val box = AnimalHint(frameCenter, .42f, .5f, false)
    private val centre = box.copy(source = RegionSource.CENTRE)
    private val cue = centre.copy(source = RegionSource.MOVEMENT)

    @Test fun nonAnimalMassCanVetoACandidateAndCannotInflateScores() {
        val labels = listOf(fox, null, null)
        assertTrue(worldScores(floatArrayOf(3f, 4f, -3f), labels).isEmpty())
        assertTrue(worldScores(floatArrayOf(3f, 2.8f, 2.8f), labels).isEmpty())
        assertTrue(worldScores(floatArrayOf(Float.NaN, 1f, 3f), labels).isEmpty())
        assertTrue(worldScores(floatArrayOf(9f), labels).isEmpty())
        assertEquals(.57612f, worldScores(floatArrayOf(5f, 4f, 4f), labels).single().score, .0001f)
        assertTrue(worldScores(FloatArray(10_000), List(10_000) { insect }).isEmpty())
    }

    @Test fun partialRankingKeepsOnlyEightHighestScoringAnimalsInOrder() {
        val labels = List(30) { fox.copy(name = it.toString()) }
        val logits = FloatArray(30) { (it * 7 % 30).toFloat() }
        val output = worldScores(logits, labels)
        assertEquals(logits.indices.sortedByDescending { logits[it] }.take(8).map { it.toString() }, output.map { it.name })
    }

    @Test fun mammalUsesDiaryButNeverBirdSeasonOrHabitatAndDoesNotNeedAGpsFix() {
        val key = "panthera leo"
        val context = FieldContext(mapOf(key to 0f), setOf(key)) { true }
        val frame = SpeciesView(VisualReading(500, box, listOf(lion)))
        val suggestion = identifySpecies(frame, emptyList(), context, 800).single()
        assertTrue(suggestion.nearby)
        assertFalse(suggestion.seasonal || suggestion.habitat || suggestion.atypical)
        assertEquals(lion, identifySpecies(frame, emptyList(), FieldContext(), 800).single().guess)
    }

    @Test fun centreOrMovementRequiresTwoIndependentConfidentMatchingPredictions() {
        val first = VisualReading(500, centre, listOf(insect))
        fun suggest(previous: VisualReading?, latest: VisualReading = first.copy(at = 2400)) =
            identifySpecies(SpeciesView(latest, previous), emptyList(), FieldContext(), 2600)
        assertTrue(suggest(null).isEmpty())
        assertTrue(suggest(first, first).isEmpty())
        assertTrue(suggest(first.copy(hint = cue)).isEmpty())
        assertTrue(suggest(first.copy(guesses = listOf(lion))).isEmpty())
        assertTrue(suggest(first.copy(guesses = listOf(insect.copy(score = .25f)))).isEmpty())
        assertTrue(suggest(first, first.copy(at = 6000)).isEmpty())
        assertTrue(suggest(first, first.copy(at = 1900, guesses = listOf(insect.copy(score = .52f), fox.copy(score = .46f)))).isEmpty())
        assertTrue(suggest(first).single().repeated)
        assertEquals(insect, suggest(first.copy(hint = cue), first.copy(at = 1900, hint = cue)).single().guess)
    }

    @Test fun trackingCannotTransferConfirmationAcrossDifferentRegionsOrDetectorTypes() {
        val track = SpeciesTrack()
        val frame = VisualReading(1200, box, listOf(fox))
        assertTrue(track.accept(frame, box, 1500))
        assertFalse(track.accept(frame.copy(at = 1700), box.copy(bird = true), 2000))
        assertFalse(track.accept(frame.copy(at = 2100), centre, 2300))
        assertFalse(track.accept(frame.copy(at = 2300), box.copy(point = FramePoint(.90f, .5f)), 2500))
        assertTrue(track.accept(frame.copy(at = 2500, hint = cue), cue, 2600))
        assertNull(track.view?.previous)
    }

    @Test fun regionalSamplingUsesOriginalSquareAndIgnoresGridTiles() {
        val w = 64
        val h = 40
        val pixels = IntArray(w * h) { it }
        val centre = requireNotNull(inspectionCrop(pixels, w, h, 90, 800, null))
        assertEquals(40, centre.width)
        assertEquals(12, centre.argb.first())
        assertEquals(51 + w * 39, centre.argb.last())
        assertEquals(90, centre.degrees)
        assertEquals(RegionSource.CENTRE, centre.hint.source)
        assertNull(inspectionCrop(pixels, 24, 24, 0, 0, null))
        val window = ScanWindow(FramePoint(.75f, .70f), .25f, .25f)
        val geo = window.geometry(256, 160)
        fun tile(motion: Boolean) = ScanTile(ScanRequest(window, 0, 0, motion), geo, pixels)
        assertNull(inspectionCrop(pixels, w, h, 0, 500, tile(false)))
        val motion = requireNotNull(inspectionCrop(pixels, w, h, 0, 500, tile(true)))
        assertEquals(RegionSource.MOVEMENT, motion.hint.source)
        assertEquals(.75f, motion.hint.point.x, .001f)
        assertEquals(.70f, motion.hint.point.y, .001f)
    }
}
