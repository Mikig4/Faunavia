package it.faunavia.app

import org.junit.Assert.*
import org.junit.Test

class FieldCallMonitorTest {
    private val guess = CallGuess("Turdus merula", "Merlo", .81f)
    private val rate = CallBuffer.RATE

    @Test fun onlyLatestCompleteWindowCrossesTheRingBoundaryWithNoBacklog() {
        val pcm = CallBuffer()
        val data = ShortArray(9 * rate) { (it % 21357).toShort() }
        pcm.append(data, rate)
        assertNull(pcm.latest(3 * rate, 0))
        pcm.append(data.copyOfRange(rate, data.size), 8 * rate)
        val window = requireNotNull(pcm.latest(3 * rate, 0))
        assertEquals(9L * rate, window.end)
        assertArrayEquals(data.copyOfRange(6 * rate, data.size), window.pcm)
        assertNull(pcm.latest(3 * rate, window.end))
        assertEquals(44 + 2 * CallBuffer.CAPACITY, requireNotNull(pcm.wav()).size)
    }

    @Test fun overlapsAreNotRepeatsAndOldResultsExpire() {
        val history = CallHistory()
        fun sample(s: Int, vararg guesses: CallGuess) = history.update(s.toLong() * rate, guesses.toList())
        for (s in 3..5) {
            assertFalse(sample(s, guess).single().repeated)
            assertFalse(history.alert)
        }
        assertTrue(sample(6, guess).single().repeated)
        assertTrue(history.alert)
        assertEquals(1, sample(7).single().ageSeconds)
        assertTrue(sample(8, guess).single().repeated)
        assertFalse(history.alert)
        assertTrue(sample(15).isEmpty())
        assertFalse(sample(16, guess).single().repeated)
    }

    @Test fun aWeakSoundNeverVibratesAndASingleWeakWindowIsHidden() {
        val history = CallHistory()
        val weak = listOf(guess.copy(score = .4f))
        assertTrue(history.update(3L * rate, weak).isEmpty())
        assertTrue(history.update(6L * rate, weak).single().repeated)
        assertFalse(history.alert)
        assertTrue(history.update(14L * rate, listOf(guess.copy(score = .19f))).isEmpty())
    }
}
