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

    @Test fun highNotesNeedSupportInTheSameBandAndNoConflictingThirdVoice() = runBlocking {
        val faint = weak.copy(score = .16f)
        val original = listOf(first, faint)
        val other = CallGuess("Turdus merula", "Merlo", .46f)
        suspend fun checkCase(
            broad: List<CallGuess> = listOf(first, weak), upper: List<CallGuess> = listOf(weak.copy(score = .66f)),
            lower: List<CallGuess> = listOf(first), raw: List<CallGuess> = original,
        ): List<CallGuess> {
            val passes = ArrayDeque(listOf(raw, emptyList(), broad, upper, lower))
            return CallOverlap { _, _ -> passes.removeFirst() }.analyze(tone(5300), 3000, rate)
        }
        val accepted = checkCase()
        assertEquals(listOf(first, faint.copy(background = true)), accepted)
        assertTrue(accepted.last().distinct)
        assertFalse(faint.distinct)
        assertEquals(original, checkCase(broad = listOf(first)))
        assertEquals(original, checkCase(broad = listOf(first, other, weak)))
        assertEquals(original, checkCase(upper = listOf(weak.copy(score = .95f), other)))
        assertEquals(original, checkCase(upper = listOf(weak.copy(score = .65f), first.copy(score = .50f))))
        assertEquals(original, checkCase(lower = listOf(first.copy(score = .84f))))
        assertEquals(original, checkCase(lower = listOf(weak)))
        assertEquals(original, checkCase(upper = listOf(other.copy(score = .98f))))
        val close = original + other.copy(score = .15f)
        assertEquals(close, checkCase(raw = close))
    }

    @Test fun moderateHighNotesRequireBothSplitsToAgreeOnDirectionAndStrength() = runBlocking {
        suspend fun recovered(a: Float, b: Float, reversed: Boolean = false): Boolean {
            val main = listOf(first)
            val high = listOf(weak.copy(score = a))
            val answers = ArrayDeque(listOf(raw, if (reversed) high else main, if (reversed) main else high,
                listOf(weak.copy(score = b)), main))
            return CallOverlap { _, _ -> answers.removeFirst() }.analyze(tone(5500), 3000, rate).last().background
        }
        assertTrue(recovered(.36f, .24f))
        assertTrue(recovered(.26f, .34f))
        assertFalse(recovered(.36f, .24f, reversed = true))
        assertFalse(recovered(.31f, .31f))
        assertFalse(recovered(.38f, .22f))
    }

    @Test fun optionalSplitHonorsBandwidthCancellationAndInferenceBudget() = runBlocking {
        val firstPass = listOf(raw, listOf(first), listOf(weak.copy(score = .36f)))
        for (hz in listOf(8000, 11025, 16000, 44100, 48000)) {
            val answers = firstPass + listOf(listOf(weak.copy(score = .24f)), listOf(first))
            var count = 0
            val result = CallOverlap { signal, inputRate ->
                assertEquals(hz, inputRate)
                assertEquals(hz * 3, signal.size)
                answers[count++]
            }.analyze(ShortArray(3 * hz), 3000, hz)
            assertEquals(if (hz < 12000) 3 else 5, count)
            assertEquals(hz >= 12000, result.last().background)
        }
        var index = 0
        val unavailable = CallOverlap { _, _ -> firstPass.getOrNull(index++) ?: error("Extra pass unavailable") }
        assertEquals(raw, unavailable.analyze(tone(4700), 3000, rate))
        index = 0
        val cancel = CallOverlap { _, _ -> firstPass.getOrNull(index++) ?: throw kotlinx.coroutines.CancellationException() }
        try {
            cancel.analyze(tone(4700), 3000, rate)
            fail("Cancellation must not be converted to an ordinary result")
        } catch (_: kotlinx.coroutines.CancellationException) {
            assertEquals(4, index)
        }
    }
}
