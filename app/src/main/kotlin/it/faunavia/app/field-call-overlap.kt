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
        if (second == null || second.score < .20f) {
            if (primary.score >= .75f) {
                val key = primary.scientific
                references.remove(key)
                if (references.size >= 6) references.remove(references.keys.first())
                references[key] = Reference(endMs, rate,
                    fingerprint(focusBand(pcm, rate, false)), fingerprint(focusBand(pcm, rate, true)))
            }
            return raw
        }
        // Never union predictions from filtered signals. Require BOTH original names to
        // lead distinct bands. The two filters still represent a single instant in history.
        if (!second.score.isFinite() || second.score >= .55f || second.scientific == primary.scientific) return raw
        // A near tie for second place is not resolved reliably by a band filter.
        if (second.score - (raw.getOrNull(2)?.score ?: 0f) < .08f) return raw
        val low = focusBand(pcm, rate, false)
        val high = focusBand(pcm, rate, true)
        val leaders = try {
            currentCoroutineContext().ensureActive()
            val lower = classify(low, rate)
            val name = lower.firstOrNull()?.scientific ?: return raw
            if (name != primary.scientific && name != second.scientific) return raw
            currentCoroutineContext().ensureActive()
            listOf(lower, classify(high, rate))
        } catch (cancel: CancellationException) {
            throw cancel
        } catch (_: Exception) {
            return raw
        }
        val index = leaders.indexOfFirst { it.firstOrNull()?.scientific == second.scientific }
        if (index < 0) return raw
        val dominant = leaders[1 - index].firstOrNull() ?: return raw
        val alternate = leaders[index].first()
        if (dominant.scientific != primary.scientific || dominant.score !in .65f..1f ||
            alternate.score !in .60f..1f) return raw
        // Lossy video can weaken the filtered note. Accept a moderate leader only if the
        // unfiltered voice is clear too and the two bands decisively prefer different names.
        val clearPair = second.score >= .40f && dominant.score >= .85f &&
            alternate.score - (leaders[index].getOrNull(1)?.score ?: .15f) >= .30f
        if (alternate.score < .80f && !clearPair) {
            val ref = references[second.scientific] ?: return raw
            if (endMs - ref.at < 3000) return raw
            val previous = if (index == 0) ref.low else ref.high
            val now = fingerprint(if (index == 0) low else high)
            if (previous.indices.sumOf { abs(previous[it] - now[it]) } / previous.size > .075) return raw
        }
        // Preserve the original confidence, including for directional measurements.
        return raw.mapIndexed { i, guess -> if (i == 1) guess.copy(background = true) else guess }
    }
}

/** Two cascaded Butterworth sections per band. Smooth gain between 100 ms energy
 * measurements to attenuate steady background without cutting or repeating a short note.
 */
internal fun focusBand(pcm: ShortArray, rate: Int, high: Boolean): ShortArray {
    require(rate in 8000..48000 && pcm.size == 3 * rate)
    val k = tan(PI * 1400 / rate)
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
