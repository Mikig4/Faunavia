package it.faunavia.app

import kotlin.math.PI
import kotlin.math.sin
import kotlinx.coroutines.runBlocking
import org.junit.Assert.*
import org.junit.Test

class FieldCallOverlapTest {
    private val first = CallGuess("Columba palumbus", "Colombaccio", .88f)
    private val weak = CallGuess("Galerida cristata", "Cappellaccia", .25f)
    private val raw = listOf(first, weak)
    private val rate = 16000
    private fun tone(hz: Int) = ShortArray(rate * 3) { (5000 * sin(it * 2 * PI * hz / rate)).toInt().toShort() }

    @Test fun rejectsNewNamesOneBandAndUncertainPrimaryAndKeepsRawOnFailure() = runBlocking {
        val other = CallGuess("Turdus merula", "Merlo", .99f)
        for (replacement in listOf(first, other, weak.copy(score = .79f), weak.copy(score = Float.NaN))) {
            val answers = ArrayDeque(listOf(raw, listOf(first), listOf(replacement)))
            val result = CallOverlap { _, _ -> answers.removeFirst() }.analyze(tone(3200), 3000, rate)
            assertEquals(raw, result)
        }
        var count = 0
        val review = CallOverlap { _, _ -> if (++count == 1) raw else error("Optional pass unavailable") }
        assertEquals(raw, review.analyze(tone(200), 3000, rate))
        for (base in listOf(emptyList(), listOf(weak), listOf(first, other), raw + other.copy(score = .24f))) {
            count = 0
            assertEquals(base, CallOverlap { _, _ -> count++; base }.analyze(tone(1600), 3000, rate))
            assertEquals(1, count)
        }
    }

    @Test fun moderateBandLeaderRequiresClearOriginalAndNoCloseRival() = runBlocking {
        suspend fun recover(original: Float, primary: Float, rival: Float): Boolean {
            val answers = ArrayDeque(listOf(listOf(first, weak.copy(score = original)),
                listOf(first.copy(score = primary)), listOf(weak.copy(score = .65f), first.copy(score = rival))))
            return CallOverlap { _, _ -> answers.removeFirst() }.analyze(tone(3200), 3000, rate).last().background
        }
        assertTrue(recover(.43f, .90f, .23f))
        assertFalse(recover(.43f, .90f, .50f))
        assertFalse(recover(.39f, .90f, .23f))
        assertFalse(recover(.43f, .83f, .23f))
    }

    @Test fun priorSoundMustMatchSpeciesBandAndIndependentRecentWindow() = runBlocking {
        suspend fun match(hz: Int, at: Long, name: String = weak.scientific): Boolean {
            val answers = ArrayDeque(listOf(listOf(weak.copy(scientific = name, score = .92f)), raw,
                listOf(first), listOf(weak.copy(score = .68f))))
            val review = CallOverlap { _, _ -> answers.removeFirst() }
            review.analyze(tone(hz), 3000, rate)
            return review.analyze(tone(3200), at, rate).last().background
        }
        assertTrue(match(3200, 6000))
        assertFalse(match(2400, 6000))
        assertFalse(match(3200, 5999))
        assertFalse(match(3200, 63001))
        assertFalse(match(3200, 6000, first.scientific))
    }

    @Test fun separationRetainsDurationAndRejectsOppositeFrequenciesAtDifferentRates() {
        for (r in listOf(8000, 11025, 44100, 48000)) {
            for ((hz, high) in listOf(300 to false, 3000 to true)) {
                val input = ShortArray(3 * r) { (5000 * sin(it * 2 * PI * hz / r)).toInt().toShort() }
                val signal = focusBand(input, r, high)
                assertEquals(input.size, signal.size)
                fun energy(x: ShortArray) = x.sumOf { it.toDouble() * it }
                assertTrue(energy(signal) > 50 * energy(focusBand(input, r, !high)))
            }
        }
    }
}
