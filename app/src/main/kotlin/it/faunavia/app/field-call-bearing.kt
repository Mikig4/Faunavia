package it.faunavia.app

import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.log10

// A mono microphone cannot determine a bearing from a single call. Compare the same
// dominant species across the sweep, using BirdNET only for identity, never loudness.
internal fun callContrast(scientific: String, guesses: List<CallGuess>, pcm: ShortArray): Double? {
    val target = guesses.firstOrNull { it.scientific == scientific } ?: return null
    if (target.score !in .32f..1f || guesses.any {
            it.scientific != scientific && it.score >= minOf(.32f, target.score * .65f)
        }) return null
    if (pcm.size != FieldCallClassifier.SAMPLES) return null
    val block = CallBuffer.RATE / 50
    val floor = DoubleArray(pcm.size / block)
    val bursts = DoubleArray(floor.size)
    // 20 ms frames. First differences de-emphasise wind and handling rumble.
    // Keep only structured bursts, ignoring isolated clicks and broadband hiss.
    for (frame in floor.indices) {
        val start = frame * block
        var energy = 0.0
        var change = 0.0
        var correlation = 0.0
        var last = pcm[start].toDouble()
        var lag = 0.0
        for (i in start until start + block) {
            val x = pcm[i].toDouble()
            if (abs(x) >= 32760) return null
            val difference = x - last
            energy += x * x
            change += difference * difference
            correlation += difference * lag
            lag = difference
            last = x
        }
        floor[frame] = change / block
        if (change > .005 * energy && correlation > .30 * change) bursts[frame] = floor[frame]
    }
    floor.sort()
    bursts.sort()
    val signal = bursts[bursts.size - 6] // at least ~120 ms of detail
    val noise = maxOf(16.0, floor[floor.size / 4])
    if (signal < 8 * noise) return null
    return 10 * log10(signal / noise)
}

// The back of the handset is -Z in device coordinates. Its horizontal projection
// is unchanged by a portrait/landscape rotation of the screen around that axis.
internal fun callHeading(rotation: FloatArray): Double? {
    val x = -rotation[2].toDouble()
    val y = -rotation[5].toDouble()
    if (x * x + y * y !in .60..1.01) return null
    return Math.toDegrees(atan2(x, y))
}

private fun angle(degrees: Double) = ((degrees % 360 + 540) % 360) - 180

/** Guided outward and return passes, all mutations on the UI thread. */
internal class CallSweep(val target: CallGuess, private val startedMs: Long) {
    private val sectors = intArrayOf(-40, 0, 40, 40, 0, -40)
    private val readings = DoubleArray(sectors.size)
    private var reference: Double? = null
    private var heading: Double? = null
    private var lastPoseMs = -1L
    private var heldSince: Long? = null
    private var lastFrame = 0L
    private var waitingForCall = false
    private var resultMs: Long? = null
    private var best: Double? = null
    var step = 0
        private set
    var stopped: String? = null
        private set

    fun pose(timeMs: Long, degrees: Double?) {
        if (timeMs <= lastPoseMs || stopped != null) return
        if (timeMs - lastPoseMs > 300) heldSince = null
        lastPoseMs = timeMs
        heading = degrees?.takeIf { it.isFinite() }
        val current = heading
        if (reference == null) reference = current
        if (resultMs != null) return
        if (current == null || abs(angle(requireNotNull(reference) + sectors[step] - current)) > 9) {
            heldSince = null
            waitingForCall = false
        } else if (heldSince == null) heldSince = timeMs
    }

    fun listen(end: Long, endMs: Long?, contrast: Double?, now: Long) {
        val since = heldSince ?: return
        if (resultMs != null || stopped != null || endMs == null || now - lastPoseMs !in 0L..300L ||
            now - endMs !in 0L..2000L || endMs - since < 3000 || end - lastFrame < FieldCallClassifier.SAMPLES) return
        if (contrast == null || !contrast.isFinite()) {
            waitingForCall = true
            return
        }
        readings[step++] = contrast
        lastFrame = end
        heldSince = null
        waitingForCall = false
        if (step < readings.size) return
        val outward = strongest(0..2)
        val inward = strongest(3..5)
        if (outward == null || outward != inward) {
            stopped = "Nessun settore chiaro nei due passaggi."
        } else {
            best = requireNotNull(reference) + outward
            resultMs = now
        }
    }

    private fun strongest(indices: IntRange): Int? {
        val peak = indices.maxBy { readings[it] }
        if (indices.any { it != peak && readings[peak] - readings[it] < 3.0 }) return null
        return sectors[peak]
    }

    fun stop(reason: String) {
        stopped = reason
    }

    fun guidance(now: Long): String {
        stopped?.let { return it }
        val result = resultMs
        if (result != null && now - result > 20_000) stop("Indicazione scaduta.")
        if (result == null && now - startedMs >= 90_000) stop("Richiami insufficienti nei due passaggi.")
        if (now - maxOf(startedMs, lastPoseMs) > 2000) stop("Sensore di rotazione non disponibile.")
        stopped?.let { return it }
        val current = heading
        if (current == null || now - lastPoseMs > 300) return "Tieni il telefono verticale, dorso verso il canto."
        val goal = best ?: (requireNotNull(reference) + sectors[step])
        val delta = angle(goal - current)
        val side = if (delta < 0) "a sinistra" else "a destra"
        val turn = if (abs(delta) > 65) "molto $side" else side
        if (result != null) {
            val direction = if (abs(delta) < 20) "davanti a te" else turn
            return "Richiamo più netto $direction · settore da verificare"
        }
        val label = "${step + 1}/6"
        if (abs(delta) > 9) return "$label · Ruota lentamente $side"
        if (waitingForCall) return "$label · Attendo un richiamo isolato di ${target.name}"
        val elapsed = heldSince?.let { now - it } ?: 0L
        val seconds = 3 - elapsed / 1000
        return if (seconds > 0) "$label · Resta fermo per $seconds s"
        else "$label · Resta fermo, verifico il richiamo…"
    }
}
