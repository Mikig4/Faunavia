package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class OfflineRecognitionTest {
    private val bird = AnimalHint(FramePoint(.3f, .5f), .22f, .25f, true)
    private val whitethroat = VisualGuess("Curruca communis", "Sterpazzola", .85f)
    private val robin = VisualGuess("Erithacus rubecula", "Pettirosso", .9f)
    private val tiger = VisualGuess("Panthera tigris", "Tigre", .42f, "Mammalia")

    @Test fun nonAnimalVetoAndStrongOrNonAvianAnswersNeverOpenTheSecondModel() {
        val rejected = worldScores(floatArrayOf(2f, 4f), listOf(whitethroat, null), reviewBird = true)
        val minority = worldScores(floatArrayOf(4f, 3.9f, 3.8f), listOf(robin, null, null), reviewBird = true)
        assertTrue(rejected.isEmpty() && minority.isEmpty())
        fun forbidden(): List<VisualGuess> = error("Unexpected EU inference")
        assertTrue(reviewBird(rejected, true, ::forbidden).isEmpty())
        assertEquals(listOf(robin), reviewBird(listOf(robin), true, ::forbidden))
        assertEquals(listOf(tiger), reviewBird(listOf(tiger), true, ::forbidden))
        val weak = listOf(robin.copy(score = .25f))
        assertEquals(weak, reviewBird(weak, false, ::forbidden))
        assertEquals(weak, reviewBird(weak, true) { emptyList() })
    }

    @Test fun reviewedGenusChangesUnifyEvidenceAndConflictsWithholdTheSuggestion() {
        val old = VisualGuess("Sylvia communis", "Sylvia communis", .41f)
        assertEquals(whitethroat.copy(score = .41f), old.fieldName())
        assertEquals(speciesKey("Curruca curruca"), speciesKey("Sylvia curruca"))
        assertEquals(speciesKey("Curruca melanocephala"), speciesKey("Sylvia melanocephala"))
        assertNotEquals(speciesKey("Sylvia atricapilla"), speciesKey("Curruca communis"))
        val result = reviewBird(listOf(old), true) { listOf(whitethroat) }.single()
        assertEquals(BirdReview.BOTH, result.review)
        assertEquals(old.score, result.score, 0f)
        assertTrue(reviewBird(listOf(old), true) { listOf(robin) }.isEmpty())
        val unclear = listOf(old.copy(score = .14f))
        assertTrue(reviewBird(unclear, true) { listOf(robin.copy(score = .49f)) }.isEmpty())
    }

    @Test fun diffuseAvianOutputCanRecoverOnlyWithIndependentLiveSupport() {
        val labels = List(12) { robin.copy(scientific = "Test bird$it") }
        val logits = FloatArray(labels.size)
        assertTrue(worldScores(logits, labels).isEmpty())
        val uncertain = worldScores(logits, labels, reviewBird = true)
        assertTrue(uncertain.first().score < .10f)
        val guess = reviewBird(uncertain, true) { listOf(whitethroat) }.single()
        assertEquals(BirdReview.SPECIALIST, guess.review)
        val reading = VisualReading(1400, bird, listOf(guess))
        fun suggestions(prior: VisualReading? = null, calls: List<RecentCall> = emptyList()) =
            identifySpecies(SpeciesView(reading, prior), calls, FieldContext(), 1500)
        assertTrue(suggestions().isEmpty())
        assertTrue(suggestions(reading).isEmpty())
        assertTrue(suggestions(reading.copy(at = 100, hint = bird.copy(point = FramePoint(.9f, .5f)))).isEmpty())
        assertTrue(suggestions(reading.copy(at = 100)).single().repeated)
        val call = RecentCall(CallGuess("Sylvia communis", "Sterpazzola", .80f), true, 1100)
        assertTrue(suggestions(calls = listOf(call)).single().heard)
        assertTrue(suggestions(calls = listOf(call.copy(repeated = false))).isEmpty())
        assertTrue(suggestions(calls = listOf(call.copy(at = -21_000))).isEmpty())
    }

    @Test fun progressiveGridCoversBothOrientationsAndRevisitsMovementWithoutStarvingWideChecks() {
        for ((w, h) in listOf(1920 to 1080, 1080 to 1920)) {
            val path = ScanPath()
            val pass = List(110) { path.next(w, h, null, progressive = true) }
            val details = pass.filter { maxOf(it.width, it.height) < .4f }
            assertEquals(20, details.distinct().size)
            assertEquals(30, pass.count { it == ScanWindow.FULL })
            for (x in 0..20) for (y in 0..20) {
                val point = FramePoint(x / 20f, y / 20f)
                assertTrue("No fine scan at $point", details.any {
                    val tile = it.geometry(w, h)
                    point.x * tile.fullWidth in tile.left.toFloat()..(tile.left + tile.width).toFloat() &&
                        point.y * tile.fullHeight in tile.top.toFloat()..(tile.top + tile.height).toFloat()
                })
            }
            path.reset()
            val cue = FramePoint(.96f, .04f)
            val turns = List(6) { path.next(w, h, cue, progressive = true) }
            assertEquals(cue, turns[0].center)
            assertEquals(ScanWindow.FULL, turns[1])
            assertEquals(cue, turns[2].center)
            assertTrue(turns[2].width < turns[0].width)
            assertEquals(2, turns.count { it.center == cue })
        }
    }

    @Test fun manualCropIsBoundToTheTapAndNeverBecomesADetection() {
        val point = FramePoint(.98f, .05f)
        val window = ScanWindow.around(point, .13f, 640, 480)
        val geometry = window.geometry(640, 480)
        val pixels = IntArray(geometry.width * geometry.height)
        val tile = ScanTile(ScanRequest(window, 250, 300, target = point), geometry, pixels)
        val crop = requireNotNull(inspectionCrop(pixels, geometry.width, geometry.height, 0, 300, tile))
        assertEquals(RegionSource.SELECTED, crop.hint.source)
        assertTrue(crop.hint.covers(point))
        assertFalse(crop.hint.covers(frameCenter))
        assertFalse(sameSubject(crop.hint, crop.hint.copy(source = RegionSource.CENTRE)))
        assertNull(subjectDetail(crop))
    }
}
