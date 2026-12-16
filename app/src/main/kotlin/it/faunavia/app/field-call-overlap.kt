package it.faunavia.app

import kotlin.math.PI
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.math.sqrt
import kotlin.math.tan
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.ensureActive

/** One instance per listening session or film. Keep only a handful of short correlation vectors. */
internal class CallOverlap(private val classify: (ShortArray, Int) -> List<CallGuess>) {
    private data class Reference(val at: Long, val rate: Int, val low: DoubleArray, val high: DoubleArray)
    private val references = linkedMapOf<String, Reference>()

    suspend fun analyze(pcm: ShortArray, endMs: Long, rate: Int = CallBuffer.RATE): List<CallGuess> {
        val raw = classify(pcm, rate)
        val primary = raw.firstOrNull() ?: return raw
        if (primary.score !in .55f..1f || pcm.size != 3 * rate || rate !in 8000..48000) return raw
        references.values.removeAll { endMs - it.at !in 0L..60_000L || it.rate != rate }
        val second = raw.getOrNull(1)
        val keepReference = (second == null || second.score < .20f) && primary.score >= .75f
        // Only review the original runner-up. Never union names from the filtered signals.
        val eligible = second != null && second.score in .15f..1f && second.score < .55f &&
            second.scientific != primary.scientific && second.score - (raw.getOrNull(2)?.score ?: 0f) >= .08f
        if (!keepReference && !eligible) return raw
        val low = focusBand(pcm, rate, false)
        val high = focusBand(pcm, rate, true)
        if (keepReference) {
            val key = primary.scientific
            references.remove(key)
            if (references.size >= 6) references.remove(references.keys.first())
            references[key] = Reference(endMs, rate, fingerprint(low), fingerprint(high))
        }
        if (!eligible || (rate < 12_000 && second.score < .20f)) return raw
        val confirmed = try {
            val lower = infer(low, rate)
            // A strong third name rules out the fallback. It also cannot win a pair.
            if (lower.firstOrNull()?.let { it.score >= .32f && it.scientific != primary.scientific &&
                    it.scientific != second.scientific } == true) return raw
            val bands = Bands(lower, infer(high, rate))
            val earlier = if (second.score >= .20f) bands.pair(primary, second) else null
            (earlier != null && confirmedAt1400(earlier, second, endMs, low, high)) ||
                confirmedAt4200(pcm, rate, primary, second, bands, earlier)
        } catch (cancel: CancellationException) {
            throw cancel
        } catch (_: Exception) {
            false
        }
        // All passes still represent just one vote. Directional contrast uses the raw scores.
        if (!confirmed) return raw
        return raw.mapIndexed { i, guess -> if (i == 1) guess.copy(background = true) else guess }
    }

    private suspend fun infer(samples: ShortArray, rate: Int): List<CallGuess> {
        currentCoroutineContext().ensureActive()
        return classify(samples, rate)
    }

    private data class BandPair(val high: Boolean, val main: Float, val alternate: Float, val margin: Float) {
        fun agreesWith(other: BandPair): Boolean =
            high == other.high && minOf(main, other.main) >= .80f &&
                minOf(alternate, other.alternate) >= .20f && maxOf(alternate, other.alternate) >= .32f &&
                minOf(margin, other.margin) >= .08f
    }

    private class Bands(val low: List<CallGuess>, val high: List<CallGuess>) {
        fun pair(primary: CallGuess, second: CallGuess): BandPair? {
            val highVoice = high.firstOrNull()?.scientific == second.scientific
            val main = (if (highVoice) low else high).firstOrNull() ?: return null
            val others = if (highVoice) high else low
            val alternate = others.firstOrNull() ?: return null
            if (main.scientific != primary.scientific || alternate.scientific != second.scientific ||
                main.score !in 0f..1f || alternate.score !in 0f..1f) return null
            return BandPair(highVoice, main.score, alternate.score,
                alternate.score - (others.getOrNull(1)?.score ?: .15f))
        }

        fun conflict(primary: CallGuess, second: CallGuess) = (low + high).any {
            it.score >= .32f && it.scientific != primary.scientific && it.scientific != second.scientific
        }
    }

    private fun confirmedAt1400(
        pair: BandPair, second: CallGuess, endMs: Long, low: ShortArray, high: ShortArray,
    ): Boolean {
        if (pair.main < .65f || pair.alternate < .60f) return false
        if (pair.alternate >= .80f) return true
        // Compression can weaken a note even when the two leaders are clear.
        if (second.score >= .40f && pair.main >= .85f && pair.margin >= .30f) return true
        val ref = references[second.scientific] ?: return false
        if (endMs - ref.at < 3000) return false
        val previous = if (pair.high) ref.high else ref.low
        val now = fingerprint(if (pair.high) high else low)
        return previous.indices.sumOf { abs(previous[it] - now[it]) } / previous.size <= .075
    }

    private suspend fun confirmedAt4200(
        pcm: ShortArray, rate: Int, primary: CallGuess, second: CallGuess, original: Bands, earlier: BandPair?,
    ): Boolean {
        // Keep enough bandwidth above 4.2 kHz. Require support in the same direction at
        // 1.4 kHz even when both voices originally belonged to the same broad band.
        if (rate < 12_000 || original.conflict(primary, second)) return false
        fun supports(band: List<CallGuess>) = band.any { it.scientific == second.scientific && it.score >= .20f }
        if (!supports(original.low) && !supports(original.high)) return false
        fun isolate(high: Boolean): ShortArray {
            val samples = filterBand(pcm, rate, high, 4200)
            return ShortArray(samples.size) { samples[it].roundToInt().coerceIn(-32768, 32767).toShort() }
        }
        val high = infer(isolate(true), rate)
        val leader = high.firstOrNull()?.scientific ?: return false
        if (leader != primary.scientific && leader != second.scientific) return false
        val split = Bands(infer(isolate(false), rate), high)
        if (split.conflict(primary, second)) return false
        val pair = split.pair(primary, second) ?: return false
        if (pair.main >= .85f && pair.alternate >= .55f && pair.margin >= .20f &&
            supports(if (pair.high) original.high else original.low)) return true
        return earlier != null && pair.agreesWith(earlier)
    }
}

/** Two cascaded Butterworth sections per band. */
private fun filterBand(pcm: ShortArray, rate: Int, high: Boolean, cutoff: Int): FloatArray {
    require(rate in 8000..48000 && pcm.size == 3 * rate && 2 * cutoff < rate)
    val k = tan(PI * cutoff / rate)
    val norm = 1.0 / (1 + sqrt(2.0) * k + k * k)
    val b = if (high) norm else k * k * norm
    val b1 = if (high) -2 * b else 2 * b
    val a1 = 2 * (k * k - 1) * norm
    val a2 = (1 - sqrt(2.0) * k + k * k) * norm
    val samples = FloatArray(pcm.size) { pcm[it].toFloat() }
    repeat(2) {
        var z1 = 0.0
        var z2 = 0.0
        for (i in samples.indices) {
            val x = samples[i]
            val y = b * x + z1
            z1 = b1 * x - a1 * y + z2
            z2 = b * x - a2 * y
            samples[i] = y.toFloat()
        }
    }
    return samples
}

/** Smooth gain between 100 ms energy measurements without cutting or repeating a short note. */
internal fun focusBand(pcm: ShortArray, rate: Int, high: Boolean): ShortArray {
    val samples = filterBand(pcm, rate, high, 1400)
    val energy = DoubleArray(30)
    for (i in samples.indices) energy[i * 10 / rate] += (samples[i] * samples[i]).toDouble()
    val mean = energy.average().coerceAtLeast(1.0)
    val gain = energy.map { .30 + .70 * minOf(1.0, it / mean) }
    return ShortArray(pcm.size) { i ->
        val t = (i * 10.0 / rate - .5).coerceIn(0.0, 29.0)
        val j = t.toInt()
        val g = gain[j] + (gain[minOf(j + 1, 29)] - gain[j]) * (t - j)
        (samples[i] * g).roundToInt().coerceIn(-32768, 32767).toShort()
    }
}

// Level-independent spectral shape, compared only at the same sample rate and in the same band.
private fun fingerprint(samples: ShortArray): DoubleArray {
    val lags = intArrayOf(1, 3, 5, 8, 12, 19, 27, 38, 51, 74)
    val sums = DoubleArray(lags.size)
    var energy = 0.0
    for (i in lags.last() until samples.size step 5) {
        val x = samples[i].toDouble()
        energy += x * x
        for (j in lags.indices) sums[j] += x * samples[i - lags[j]]
    }
    return DoubleArray(sums.size) { sums[it] / maxOf(1.0, energy) }
}
