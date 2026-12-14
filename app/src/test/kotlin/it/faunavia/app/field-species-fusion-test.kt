package it.faunavia.app

import it.faunavia.domain.GeoPoint
import it.faunavia.local.FieldRecord
import java.time.LocalDate
import org.junit.Assert.*
import org.junit.Test

class FieldSpeciesFusionTest {
    private val bird = AnimalHint(frameCenter, .2f, .18f, true)
    private val robin = VisualGuess("Erithacus rubecula", "Pettirosso", .36f)
    private val finch = VisualGuess("Fringilla coelebs", "Fringuello", .32f)
    private val voice = RecentCall(CallGuess("Fringilla coelebs", "Fringuello", .8f), true, 5000)
    private fun view(vararg guesses: VisualGuess) = SpeciesView(VisualReading(5000, bird, guesses.toList()))

    @Test fun recentSongCanResolveATieButOtherSingersDoNotCreateSightings() {
        val frame = view(robin, finch)
        assertTrue(identifySpecies(frame, emptyList(), FieldContext(), 5200).isEmpty())
        val result = identifySpecies(frame, listOf(voice), FieldContext(), 5200)
        assertEquals(listOf(finch, robin), result.map { it.guess })
        assertTrue(result.first().heard)
        assertFalse(result.last().heard)
        assertTrue(identifySpecies(view(), listOf(voice), FieldContext(), 5200).isEmpty())
        assertFalse(identifySpecies(view(robin), listOf(voice), FieldContext(), 5200).single().heard)
        assertTrue(identifySpecies(frame, listOf(voice), FieldContext(), 25000).isEmpty())
        assertTrue(identifySpecies(frame, listOf(voice), FieldContext(), 4999).isEmpty())
    }

    @Test fun ambiguousImageAndAudioAreNotEnoughEvenWithAllLocalSignals() {
        val context = FieldContext(mapOf("fringilla coelebs" to .99f), setOf("fringilla coelebs")) { true }
        val weak = view(finch.copy(score = .06f))
        assertTrue(identifySpecies(weak, listOf(voice), context, 5001).isEmpty())
        assertTrue(identifySpecies(view(robin, finch), emptyList(), context, 5001).isEmpty())
        assertTrue(identifySpecies(view(finch.copy(score = Float.NaN)), listOf(voice), context, 5001).isEmpty())
        val mammal = SpeciesView(VisualReading(3000, bird.copy(bird = false), listOf(finch.copy(score = .90f))))
        assertTrue(identifySpecies(mammal, listOf(voice), context, 5001).isEmpty())
    }

    @Test fun aSingleCallCannotRescueAPoorCrop() {
        val frame = view(finch.copy(score = .14f))
        val soft = voice.copy(guess = voice.guess.copy(score = .37f))
        for (call in listOf(voice.copy(repeated = false), soft)) {
            assertTrue(identifySpecies(frame, listOf(call), FieldContext(), 5200).isEmpty())
        }
        assertTrue(identifySpecies(frame, listOf(voice), FieldContext(), 5200).single().heard)
    }

    @Test fun displaysIndividualReasonsAndRetainsClearAtypicalSpecies() {
        val key = speciesKey("Fringilla coelebs Linnaeus, 1758")
        val context = FieldContext(mapOf(key to .38f), setOf(key)) { it == finch.scientific }
        val result = identifySpecies(view(robin, finch), listOf(voice), context, 5100).first()
        assertTrue(result.nearby && result.seasonal && result.habitat && result.heard)
        assertEquals(finch, result.guess)
        val rare = FieldContext(mapOf(key to .003f))
        assertTrue(identifySpecies(view(finch.copy(score = .42f)), emptyList(), rare, 5200).isEmpty())
        assertTrue(identifySpecies(view(finch.copy(score = .9f)), emptyList(), rare, 5200).single().atypical)
    }

    @Test fun noTaxonomicGuessFromSimilarNamesOrOldOrWeakCalls() {
        val frame = view(robin, finch)
        val wrong = voice.copy(guess = voice.guess.copy(scientific = "Fringilla montifringilla"))
        val weak = voice.copy(guess = voice.guess.copy(score = .45f), repeated = false)
        val bad = voice.copy(guess = voice.guess.copy(score = Float.NaN))
        assertTrue(identifySpecies(frame, listOf(wrong, weak, bad), FieldContext(), 5200).isEmpty())
        assertEquals("fringilla coelebs", speciesKey("  Fringilla  coelebs  Linnaeus  "))
    }

    @Test fun repeatedFrameMustBelongToSameAnimalAndRemainRecent() {
        val track = SpeciesTrack()
        val frame = view(finch).reading
        assertTrue(track.accept(frame, bird, 5200))
        assertFalse(track.accept(frame, bird, 5300))
        assertTrue(identifySpecies(track.view!!, emptyList(), FieldContext(), 5300).isEmpty())
        val next = frame.copy(at = 6600)
        assertFalse(track.accept(next, bird.copy(point = FramePoint(.85f, .5f)), 6700))
        assertFalse(track.accept(next, null, 6700))
        assertTrue(track.accept(next, bird, 6700))
        assertTrue(identifySpecies(track.view!!, emptyList(), FieldContext(), 6800).single().repeated)
        track.reset()
        assertFalse(track.accept(next, bird, 9500))
        assertNull(track.view)
    }

    @Test fun seasonUsesFourBinsPerMonthIncludingLeapDays() {
        assertEquals(1, fieldWeek(LocalDate.of(2026, 1, 1)))
        assertEquals(8, fieldWeek(LocalDate.of(2024, 2, 29)))
        assertEquals(9, fieldWeek(LocalDate.of(2026, 3, 1)))
        assertEquals(48, fieldWeek(LocalDate.of(2026, 12, 31)))
    }

    @Test fun historyCountsOnlyNearbyRecordsWithoutDoubleCountingOrLongitudeDiscontinuity() {
        val record = FieldRecord(finch.scientific, 45.0, -179.99)
        val far = FieldRecord(robin.scientific, 45.0, 179.50)
        val point = GeoPoint(45.0, 179.99)
        assertEquals(setOf("fringilla coelebs"), localHistory(point, listOf(record, record, far)))
        assertTrue(localHistory(point, emptyList()).isEmpty())
    }
}
