package it.faunavia.app

import java.nio.FloatBuffer
import kotlin.math.PI
import kotlin.math.sin
import org.junit.Assert.*
import org.junit.Test

class MediaRecognitionTest {
    private val bird = AnimalHint(FramePoint(.3f, .4f), .2f, .2f, true)
    private val robin = VisualGuess("Erithacus rubecula", "Pettirosso", .9f)
    private val blackbird = VisualGuess("Turdus merula", "Merlo", .91f)

    private fun reading(at: Long, x: Float = .3f, quality: Float = 32f, level: Int = 60) =
        MediaReading(at, bird.copy(point = FramePoint(x, .4f)), robin, .65f, quality, IntArray(16) { level })

    @Test fun noSingleOrDuplicateTimeCanSupplyTwoVideoVotes() {
        val tracks = MediaTracks()
        val frame = reading(250)
        tracks.addFrame(listOf(frame))
        assertEquals(1, tracks.results(photo = true).size)
        tracks.addFrame(listOf(frame))
        assertTrue(tracks.results(photo = false).isEmpty())
        tracks.addFrame(listOf(reading(4000)))
        assertTrue(tracks.results(photo = false).isEmpty())
        val unclear = MediaTracks()
        unclear.addFrame(listOf(frame.copy(guess = robin.copy(score = .65f, review = BirdReview.SPECIALIST))))
        assertTrue(unclear.results(photo = true).isEmpty())
    }

    @Test fun keepsTwoSimilarSubjectsSeparateWhenTheirOrderChangesAndDiscardsBlur() {
        val tracks = MediaTracks()
        tracks.addFrame(listOf(reading(100), reading(100, .82f, 27f, 195)))
        tracks.addFrame(listOf(reading(850, .80f, 41f, 191), reading(850, .32f, 6f)))
        tracks.addFrame(listOf(reading(1600, .35f, 36f), reading(1600, .75f, 24f, 192)))
        val results = tracks.results(photo = false).sortedBy { it.area!!.point.x }
        assertEquals(listOf(2, 3), results.map { it.frames })
        assertEquals(listOf(1600L, 850L), results.map { it.bestMs })
        assertEquals(listOf(robin.scientific, robin.scientific), results.map { it.scientific })
    }

    @Test fun contradictoryVotesOrAnAbruptAppearanceChangeCannotConfirmASpecies() {
        val tracks = MediaTracks()
        tracks.addFrame(listOf(reading(100)))
        tracks.addFrame(listOf(reading(850).copy(guess = blackbird)))
        tracks.addFrame(listOf(reading(1600, level = 210)))
        assertTrue(tracks.results(photo = false).isEmpty())
        tracks.addFrame(listOf(reading(2300, level = 205)))
        val result = tracks.results(photo = false).single()
        assertEquals(1600L, result.startMs)
        assertEquals(2, result.frames)
    }

    @Test fun audioRequiresMatchingBinomialAndOverlappingIntervalAndNeverCreatesAnImage() {
        val seen = MediaSighting("Sterpazzola", "Curruca communis", 3000, 4800, 3, 3800, bird)
        val earlier = MediaSighting("Sterpazzola", "Sylvia communis", 0, 3000, 0, heard = true)
        val different = MediaSighting(blackbird.name, blackbird.scientific, 3000, 6000, 0, heard = true)
        val later = earlier.copy(startMs = 6000, endMs = 9000)
        val other = listOf(earlier, different, later)
        val noMatch = joinMediaSignals(listOf(seen), other)
        assertFalse(noMatch.single { it.frames > 0 }.heard)
        assertEquals(other, noMatch.filter { it.bestMs == null })
        val match = joinMediaSignals(listOf(seen), other + earlier.copy(startMs = 3000, endMs = 6000))
        assertEquals(seen.copy(heard = true), match.single { it.frames > 0 })
        assertEquals(other, match.filter { it.bestMs == null })
        assertEquals(other, joinMediaSignals(emptyList(), other))
    }

    @Test fun schedulesCoverTheClipTailWithoutExceedingTheWorkBudget() {
        for (duration in listOf(1L, 120L, 2900L, 3000L, 3001L, 7200L, 120_000L, 120_001L, 604_800_000L)) {
            val schedule = ClipSchedule(duration)
            val targets = schedule.targets
            assertEquals(duration > 120_000, schedule.sparse)
            assertTrue(schedule.starts.size in 1..40)
            assertEquals(0L, schedule.starts.first())
            assertEquals(maxOf(0L, duration - 3000), schedule.starts.last())
            assertEquals(targets.distinct().sorted(), targets)
            assertTrue(targets.size in 1..160 && targets.all { it in 0 until duration })
            assertTrue(targets.first() <= 375 && duration - targets.last() <= 375)
        }
    }

    @Test fun preservesPitchAtCameraAndImportedAudioRatesAndRejectsShortOrSilentAudio() {
        val input = FloatBuffer.allocate(144000)
        for (rate in listOf(8000, 16000, 32000, 44100, 48000)) {
            val signal = ShortArray(rate * 3) { (sin(2 * PI * 1000 * it / rate) * 16384).toInt().toShort() }
            assertFalse(fieldCallInput(signal.copyOf(signal.size - 1), input, rate))
            assertTrue(fieldCallInput(signal, input, rate))
            assertEquals(144000, input.remaining())
            for (i in 80 until 143920 step 113)
                assertEquals("rate=$rate i=$i", .5 * sin(2 * PI * 1000 * i / 48000), input[i].toDouble(), .005)
            assertFalse(fieldCallInput(ShortArray(3 * rate), input, rate))
        }
    }
}
